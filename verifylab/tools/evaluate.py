"""Offline fixed-split evaluation of verification pairs or labeled PAD captures."""
import argparse
import csv
import json
from base64 import b64encode
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from api.app.contracts import MAX_IMAGE_BYTES
from api.app.vision import PAD, FaceModels, ImageProblem, decode_image, live_score, load_pad, pad_input


def manifest(path: Path, fields: set[str]) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or len(reader.fieldnames) != len(fields) or set(reader.fieldnames) != fields:
            raise ValueError(f"Expected columns: {', '.join(sorted(fields))}")
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Invalid manifest row {reader.line_num}.")
            rows.append({name: value.strip() for name, value in row.items()})
    if not rows or any(not all(row.values()) for row in rows):
        raise ValueError("The manifest must contain complete rows.")
    return rows


def check_splits(entries: Iterable[tuple[str, str]]) -> None:
    groups: dict[str, str] = {}
    for split, identity in entries:
        if split not in ("train", "validation", "test"):
            raise ValueError(f"Unknown split: {split}")
        if groups.setdefault(identity, split) != split:
            raise ValueError("An identity or image appears in more than one split.")


def read_image(path: Path) -> np.ndarray:
    with path.open("rb") as file:
        return decode_image(b64encode(file.read(MAX_IMAGE_BYTES + 1)).decode("ascii"))


def rates(samples: list[tuple[float, bool]], threshold: float) -> tuple[float, float]:
    positives = [score for score, label in samples if label]
    negatives = [score for score, label in samples if not label]
    if not positives or not negatives:
        raise ValueError("Each evaluated split must contain both classes.")
    return (
        sum(score >= threshold for score in negatives) / len(negatives),
        sum(score < threshold for score in positives) / len(positives),
    )


def validation_threshold(samples: list[tuple[float, bool]]) -> float:
    positives = sum(label for _, label in samples)
    negatives = len(samples) - positives
    if not positives or not negatives:
        raise ValueError("Validation must contain both classes.")
    ordered = sorted(samples, reverse=True)
    cutoff = float(np.nextafter(ordered[0][0], np.inf))
    best = (1.0, 0.0, cutoff)
    accepted_positive = accepted_negative = 0
    index = 0
    while index < len(ordered):
        cutoff = ordered[index][0]
        while index < len(ordered) and ordered[index][0] == cutoff:
            accepted_positive += ordered[index][1]
            accepted_negative += not ordered[index][1]
            index += 1
        false_accept = accepted_negative / negatives
        false_reject = 1 - accepted_positive / positives
        best = min(best, (false_accept + false_reject, false_accept, cutoff))
    return best[2]


def prepare_pad(path: Path) -> list[tuple[str, bool, Path]]:
    rows = manifest(path, {"split", "subject", "label", "image"})
    entries = [
        (row["split"], row["label"] == "live", (path.parent / row["image"]).resolve())
        for row in rows
    ]
    if any(row["label"] not in ("live", "attack") for row in rows):
        raise ValueError("Expected labels live and attack.")
    check_splits((row["split"], row["subject"]) for row in rows)
    check_splits((split, str(image)) for split, _, image in entries)
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("pad", "verify"))
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--pad-model", type=Path)
    args = parser.parse_args()

    scores: dict[str, list[tuple[float, bool]]] = {"validation": [], "test": []}
    faces = FaceModels(args.models)
    skipped = {"validation": 0, "test": 0}
    if args.task == "pad":
        session = load_pad(args.pad_model or args.models / PAD)
        name = session.get_inputs()[0].name
        for split, live, path in prepare_pad(args.manifest):
            if split == "train":
                continue
            try:
                image = read_image(path)
                tensor = pad_input(image, faces.face(image))
            except ImageProblem:
                skipped[split] += 1
                continue
            scores[split].append((live_score(session.run(None, {name: tensor})[0]), live))
        names = ("APCER", "BPCER")
    else:
        fields = {"split", "reference_subject", "selfie_subject", "reference", "selfie"}
        rows = manifest(args.manifest, fields)
        check_splits((row["split"], row[name]) for row in rows for name in ("reference_subject", "selfie_subject"))
        check_splits(
            (row["split"], str((args.manifest.parent / row[name]).resolve()))
            for row in rows for name in ("reference", "selfie")
        )
        for row in rows:
            split = row["split"]
            if split == "train":
                continue
            try:
                reference = read_image(args.manifest.parent / row["reference"])
                selfie = read_image(args.manifest.parent / row["selfie"])
                result = faces.compare(
                    faces.embedding(reference, faces.face(reference)),
                    faces.embedding(selfie, faces.face(selfie)),
                )
            except ImageProblem:
                skipped[split] += 1
                continue
            scores[split].append((result, row["reference_subject"] == row["selfie_subject"]))
        names = ("FMR", "FNMR")

    threshold = validation_threshold(scores["validation"])
    print(json.dumps({
        "threshold_from_validation": threshold,
        "test": dict(zip(names, rates(scores["test"], threshold), strict=True)),
        "scored": {split: len(items) for split, items in scores.items()},
        "unscorable": skipped,
    }, indent=2))


if __name__ == "__main__":
    main()
