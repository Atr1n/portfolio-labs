import json
from hashlib import sha256

from .model import Evidence, FailureCode, HistoryRow, Manifest, Tile

RUN = "lake-surface-2026-11-30"
DATASET = "lake-surface"
MISSING = frozenset({"01-05", "02-11", "04-17", "05-03", "07-14", "09-08", "11-19"})


def render_tile(run: str, tile: str) -> bytes:
    row, col = map(int, tile.split("-"))
    values = [
        round(12 + (row * 37 + col * 11 + x * 19 + y * 23) % 180 / 10, 1)
        for y in range(8)
        for x in range(8)
    ]
    return json.dumps(
        {"run": run, "tile": tile, "unit": "C", "width": 8, "height": 8, "pixels": values},
        separators=(",", ":"),
        sort_keys=True,
    ).encode()


def fixture() -> Evidence:
    ids = tuple(f"{row:02}-{col:02}" for row in range(12) for col in range(20))
    return Evidence(
        manifest=Manifest(
            id=RUN,
            dataset=DATASET,
            revision=1,
            expected=tuple(
                Tile(id=tile, checksum=sha256(render_tile(RUN, tile)).hexdigest()) for tile in ids
            ),
        ),
        history=tuple(
            HistoryRow(tile=tile, outcome="failed", code=FailureCode.TIMEOUT)
            if tile in MISSING
            else HistoryRow(tile=tile, outcome="exported")
            for tile in ids
        ),
    )
