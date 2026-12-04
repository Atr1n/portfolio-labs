import base64
import json
from hashlib import sha256
from typing import Protocol

from orbit_replay.catalog.fixtures import render_tile
from orbit_replay.catalog.model import Checksum, Manifest, Value

from .model import Plan
from .planning import manifest_checksum


class Outputs(Protocol):
    def checksum(self, run: str, tile: str) -> str | None: ...
    def insert(self, run: str, tile: str, data: bytes) -> None: ...


class Report(Value):
    expected: int
    present: int
    restored: int
    checksum: Checksum


def replay(plan: Plan, manifest: Manifest, outputs: Outputs) -> Report:
    if manifest_checksum(manifest) != plan.manifest_checksum:
        raise ValueError("The approved manifest no longer matches the worker manifest.")
    expected = {item.id: item.checksum for item in manifest.expected}
    if len({item.id for item in plan.tiles}) != len(plan.tiles) or any(
        expected.get(item.id) != item.checksum for item in plan.tiles
    ):
        raise ValueError("The plan contains invalid or stale tile specifications.")

    for tile in plan.tiles:
        current = outputs.checksum(plan.run_id, tile.id)
        if current is None:
            data = render_tile(plan.run_id, tile.id)
            if sha256(data).hexdigest() != tile.checksum:
                raise ValueError("Generated artifact does not match the approved manifest.")
            outputs.insert(plan.run_id, tile.id, data)
        elif current != tile.checksum:
            raise ValueError("An existing artifact has a different checksum.")

    present = {
        tile: checksum
        for tile, checksum in expected.items()
        if outputs.checksum(plan.run_id, tile) == checksum
    }
    checksum = sha256(json.dumps(present, sort_keys=True).encode()).hexdigest()
    return Report(
        expected=len(expected),
        present=len(present),
        restored=sum(tile.id in present for tile in plan.tiles),
        checksum=checksum,
    )


def checksum_header(payload: bytes) -> str:
    return base64.b64encode(sha256(payload).digest()).decode()
