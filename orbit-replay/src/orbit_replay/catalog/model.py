import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

RUN_ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,47}$"
TILE_ID_PATTERN = r"^[0-9]{2}-[0-9]{2}$"
RunId = Annotated[str, StringConstraints(pattern=RUN_ID_PATTERN)]
TileId = Annotated[str, StringConstraints(pattern=TILE_ID_PATTERN)]
Checksum = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


def valid_key(value: str, pattern: str) -> str:
    if re.fullmatch(pattern, value) is None:
        raise ValueError("Invalid resource identifier")
    return value


class Value(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tile(Value):
    id: TileId
    checksum: Checksum


class Manifest(Value):
    id: RunId
    dataset: str
    revision: int = Field(ge=1)
    expected: tuple[Tile, ...]


class FailureCode(StrEnum):
    TIMEOUT = "upstream_timeout"
    INVALID_INPUT = "invalid_input"


class HistoryRow(Value):
    tile: TileId
    outcome: Literal["exported", "failed"]
    code: FailureCode | None = None


class Evidence(Value):
    manifest: Manifest
    history: tuple[HistoryRow, ...]
