"""Fine-tune MiniFASNet V2 on licensed or consented captures."""
import argparse
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from api.app.vision import PAD, FaceModels, pad_input
from tools.evaluate import prepare_pad, read_image, rates, validation_threshold
from tools.models import export_model, torch_model


class Captures(Dataset):
    def __init__(self, entries: list[tuple[bool, Path]], faces: FaceModels):
        self.entries = entries
        self.faces = faces

    def __len__(self):
        return len(self.entries)

    def __getitem__(self, index):
        live, path = self.entries[index]
        image = read_image(path)
        tensor = pad_input(image, self.faces.face(image)).squeeze(0)
        return torch.from_numpy(tensor), int(live)


def two_classes(logits: torch.Tensor) -> torch.Tensor:
    return torch.stack((torch.logsumexp(logits[:, (0, 2)], dim=1), logits[:, 1]), dim=1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--output", type=Path, default=Path("models/fitted-pad.onnx"))
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 2:
        parser.error("Use at least one epoch and a batch size of at least two.")
    if args.output.resolve() == (args.models / PAD).resolve():
        parser.error("Write fitted weights to a new path.")
    entries = prepare_pad(args.manifest)
    faces = FaceModels(args.models)
    model = torch_model(args.models)
    torch.manual_seed(42)
    torch.set_num_threads(1)
    groups = {split: [(live, path) for name, live, path in entries if name == split] for split in ("train", "validation")}
    for split, captures in groups.items():
        if {live for live, _ in captures} != {True, False}:
            parser.error(f"{split} must contain live and attack captures.")
    train = DataLoader(Captures(groups["train"], faces), batch_size=args.batch_size, shuffle=True)
    validation = DataLoader(Captures(groups["validation"], faces), batch_size=args.batch_size)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-4)
    best_error = float("inf")
    for epoch in range(1, args.epochs + 1):
        model.train()
        # Preserve pretrained running statistics, including for a final batch of one.
        for layer in model.modules():
            if isinstance(layer, (torch.nn.BatchNorm1d, torch.nn.BatchNorm2d)):
                layer.eval()
        loss_values = []
        for images, labels in train:
            optimizer.zero_grad(set_to_none=True)
            loss = torch.nn.functional.cross_entropy(two_classes(model(images)), labels)
            loss.backward()
            optimizer.step()
            loss_values.append(loss.item())
        model.eval()
        samples: list[tuple[float, bool]] = []
        with torch.inference_mode():
            for images, labels in validation:
                scores = torch.softmax(two_classes(model(images)), dim=1)[:, 1].tolist()
                samples.extend(zip(scores, map(bool, labels.tolist()), strict=True))
        threshold = validation_threshold(samples)
        error = sum(rates(samples, threshold)) / 2
        print(f"epoch={epoch} loss={np.mean(loss_values):.5f} validation_balanced_error={error:.5f}")
        if error < best_error:
            export_model(model, args.output)
            best_error = error


if __name__ == "__main__":
    main()
