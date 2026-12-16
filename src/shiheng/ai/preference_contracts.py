"""P1 preference-memory contracts (FR-AI-12 / FR-H-15).

The profile is derived only from explicit household feedback on known recipes.
There is no free-text field and no demographic/health attribute in the input
contract, so the feature cannot infer sensitive traits.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FeedbackSignal = Literal["like", "dislike", "too_troublesome"]
FEEDBACK_SIGNALS: tuple[FeedbackSignal, ...] = ("like", "dislike", "too_troublesome")
PREFERENCE_SCHEMA_VERSION = "p1-pref-v1"


def _empty_signal_counts() -> dict[str, int]:
    return {signal: 0 for signal in FEEDBACK_SIGNALS}


class PreferenceWeights(BaseModel):
    """Configurable soft weights per explicit feedback signal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    like: float = Field(default=1.0, ge=0.0, le=2.0)
    dislike: float = Field(default=-1.0, ge=-2.0, le=0.0)
    too_troublesome: float = Field(default=-0.5, ge=-2.0, le=0.0)

    def for_signal(self, signal: FeedbackSignal) -> float:
        return float(getattr(self, signal))

    def as_dict(self) -> dict[str, float]:
        return {
            "like": float(self.like),
            "dislike": float(self.dislike),
            "too_troublesome": float(self.too_troublesome),
        }


class FeedbackRequest(BaseModel):
    """Explicit feedback on one recipe.

    ``extra="forbid"`` is a privacy boundary: callers cannot smuggle member
    demographics, health notes, free text or inferred attributes into storage.
    """

    model_config = ConfigDict(extra="forbid")

    recipe_id: str = Field(min_length=1, max_length=64)
    signal: FeedbackSignal


class FeedbackEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    household_id: str = Field(min_length=1)
    recipe_id: str = Field(min_length=1)
    signal: FeedbackSignal
    weight: float
    created_at: datetime


class PreferenceProfile(BaseModel):
    """Structured preference profile visible to the household.

    The latest explicit event per recipe wins; ``revision`` increments on every
    feedback mutation and resets to 0 when the household clears its profile.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    household_id: str = Field(min_length=1)
    schema_version: str = PREFERENCE_SCHEMA_VERSION
    revision: int = Field(default=0, ge=0)
    recipe_weights: dict[str, float] = Field(default_factory=dict)
    signal_counts: dict[str, int] = Field(default_factory=_empty_signal_counts)
    total_events: int = Field(default=0, ge=0)
    source: Literal["explicit_feedback"] = "explicit_feedback"
    sensitive_inference: Literal[False] = False
    signal_weights: dict[str, float] = Field(
        default_factory=lambda: PreferenceWeights().as_dict()
    )
    updated_at: datetime | None = None


class FeedbackResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event: FeedbackEvent
    profile: PreferenceProfile