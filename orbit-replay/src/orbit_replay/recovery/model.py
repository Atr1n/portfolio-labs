from datetime import datetime
from typing import Literal

from pydantic import Field

from orbit_replay.catalog.model import Checksum, RunId, Tile, TileId, Value


class Plan(Value):
    id: str
    run_id: RunId
    dataset: str
    manifest_revision: int
    manifest_checksum: Checksum
    expected: int
    present: int
    tiles: tuple[Tile, ...]
    blocked: tuple[TileId, ...]


class Finding(Value):
    explanation: str = Field(min_length=1, max_length=900)
    tiles: tuple[TileId, ...] = ()


class Usage(Value):
    calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    estimated_model_usd: float | None = Field(default=None, ge=0)


class Diagnosis(Value):
    finding: Finding
    usage: Usage
    engine: str


class Analysis(Value):
    plan: Plan
    diagnosis: Diagnosis
    requested_by: str
    created_at: datetime


class Approval(Value):
    note: str = Field(min_length=3, max_length=320, pattern=r"\S")


class Replay(Value):
    id: str
    status: Literal["queued", "running", "succeeded", "failed", "unverified"]
    approved_by: str
    approved_at: datetime
    note: str
    restored: int = 0
    present: int | None = None
    report_checksum: Checksum | None = None
