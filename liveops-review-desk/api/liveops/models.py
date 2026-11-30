from datetime import date, datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EventType(str, Enum):
    TOURNAMENT = "tournament"
    SEASON = "season"
    OFFER = "offer"
    CHALLENGE = "challenge"


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, max_length=120)
    game: str | None = Field(default=None, max_length=80)
    event_type: EventType | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    reward: str | None = Field(default=None, max_length=240)

    @field_validator("title", "game", "reward", mode="before")
    @classmethod
    def strip_empty(cls, value: object) -> object:
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("starts_on", "ends_on", mode="before")
    @classmethod
    def parse_date(cls, value: object) -> date | None:
        if value is None or type(value) is date:
            return value

        if isinstance(value, str) and len(value) == 10:
            try:
                parsed = date.fromisoformat(value)
                if parsed.isoformat() == value:
                    return parsed
            except ValueError:
                pass
        raise ValueError("Use a valid date in YYYY-MM-DD format.")

    @model_validator(mode="after")
    def check_dates(self) -> "Draft":
        if self.starts_on and self.ends_on and self.starts_on > self.ends_on:
            raise ValueError("The end date must be on or after the start date.")
        return self

    def is_complete(self) -> bool:
        return all((self.title, self.game, self.event_type, self.starts_on, self.ends_on))


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0, strict=True)
    draft: Draft
    approve: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_approval(self) -> "ReviewInput":
        if self.approve and not self.draft.is_complete():
            raise ValueError("Approval requires a title, game, event type and both dates.")
        return self


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class Capture(BaseModel):
    id: UUID
    filename: str
    created_at: datetime
    draft: Draft
    suggestion: Draft | None
    version: int
    reviewed_at: datetime | None
    job_status: JobStatus
    attempts: int
    job_error: str | None


class UploadResult(BaseModel):
    capture: Capture
    created: bool
