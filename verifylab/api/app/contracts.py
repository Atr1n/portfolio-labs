from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_ENCODED_IMAGE = 4 * ((MAX_IMAGE_BYTES + 2) // 3)
MAX_REQUEST_BYTES = 2 * MAX_ENCODED_IMAGE + 4096

Reference = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
]
EncodedImage = Annotated[str, StringConstraints(min_length=4, max_length=MAX_ENCODED_IMAGE)]


class Status(StrEnum):
    REVIEW = "review"
    VERIFIED = "verified"
    FLAGGED = "flagged"
    APPROVED = "approved"
    REJECTED = "rejected"


class Reason(StrEnum):
    CHECKS_PASSED = "checks_passed"
    FACE_MISMATCH = "face_mismatch"
    PRESENTATION_RISK = "presentation_risk"
    MATCH_UNCERTAIN = "match_uncertain"
    LIVENESS_UNCERTAIN = "liveness_uncertain"


class InspectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: Reference
    reference_image: EncodedImage
    selfie_image: EncodedImage


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    version: Annotated[int, Field(strict=True, ge=1)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class Signals(BaseModel):
    similarity: Annotated[float, Field(ge=-1, le=1)]
    liveness: Annotated[float, Field(ge=0, le=1)]
    latency_ms: Annotated[float, Field(ge=0)]
    model_version: str


class Result(BaseModel):
    status: Status
    reason: Reason
    signals: Signals


class Case(Result):
    id: str
    reference: str
    created_at: datetime
    version: int
    sample: bool


class Event(BaseModel):
    occurred_at: datetime
    status: Status
    actor: str
    note: str | None


class CaseDetail(Case):
    events: list[Event]


class CasePage(BaseModel):
    cases: list[Case]
    counts: dict[Status, int]
    total: int
