"""Publish/lock request contract for canteen reports (FR-C-11)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

PUBLICATION_NOTE_MAX_LENGTH = 200


class CanteenPublishRequest(BaseModel):
    """Optional release note recorded once when a report is published and locked."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    note: str | None = Field(default=None, max_length=PUBLICATION_NOTE_MAX_LENGTH)

    @field_validator("note", mode="before")
    @classmethod
    def _strip_note(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value