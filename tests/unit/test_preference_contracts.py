from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from shiheng.ai.preference import derive_profile
from shiheng.ai.preference_contracts import (
    FEEDBACK_SIGNALS,
    PREFERENCE_SCHEMA_VERSION,
    FeedbackEvent,
    FeedbackRequest,
    PreferenceWeights,
)


def _event(
    event_id: str,
    recipe_id: str,
    signal: str,
    offset_minutes: int,
) -> FeedbackEvent:
    weights = PreferenceWeights()
    return FeedbackEvent(
        id=event_id,
        household_id="h1",
        recipe_id=recipe_id,
        signal=signal,  # type: ignore[arg-type]
        weight=weights.for_signal(signal),  # type: ignore[arg-type]
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
        + timedelta(minutes=offset_minutes),
    )


def test_feedback_request_forbids_free_text_and_unknown_signals() -> None:
    with pytest.raises(ValidationError):
        FeedbackRequest.model_validate({"recipe_id": "tomato_egg", "signal": "love"})
    with pytest.raises(ValidationError):
        FeedbackRequest.model_validate(
            {"recipe_id": "tomato_egg", "signal": "like", "note": "用户可能乳糖不耐"}
        )
    with pytest.raises(ValidationError):
        FeedbackRequest.model_validate({"recipe_id": "", "signal": "like"})


def test_preference_weights_are_bounded_and_configurable() -> None:
    default = PreferenceWeights()
    assert default.as_dict() == {
        "like": 1.0,
        "dislike": -1.0,
        "too_troublesome": -0.5,
    }
    custom = PreferenceWeights(like=1.5, dislike=-0.25, too_troublesome=-0.75)
    assert custom.for_signal("like") == 1.5
    assert custom.for_signal("dislike") == -0.25
    assert custom.for_signal("too_troublesome") == -0.75
    with pytest.raises(ValidationError):
        PreferenceWeights(like=2.5)
    with pytest.raises(ValidationError):
        PreferenceWeights(dislike=0.5)
    with pytest.raises(ValidationError):
        PreferenceWeights(too_troublesome=-3.0)


def test_derive_profile_latest_event_per_recipe_wins() -> None:
    weights = PreferenceWeights()
    events = [
        _event("fb-1", "tomato_egg", "like", 0),
        _event("fb-2", "tofu_mushroom", "too_troublesome", 1),
        _event("fb-3", "tomato_egg", "dislike", 2),
    ]
    profile = derive_profile(
        "h1",
        events,
        revision=3,
        weights=weights,
        updated_at=events[-1].created_at,
    )
    assert profile.schema_version == PREFERENCE_SCHEMA_VERSION
    assert profile.revision == 3
    assert profile.total_events == 3
    assert profile.signal_counts == {"like": 1, "dislike": 1, "too_troublesome": 1}
    assert profile.recipe_weights == {"tomato_egg": -1.0, "tofu_mushroom": -0.5}
    assert profile.source == "explicit_feedback"
    assert profile.sensitive_inference is False
    assert profile.signal_weights == weights.as_dict()


def test_derive_profile_uses_event_id_as_tie_breaker_and_rounds_weights() -> None:
    same_time = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    weights = PreferenceWeights(like=0.33333)
    a = FeedbackEvent(
        id="fb-a",
        household_id="h1",
        recipe_id="tomato_egg",
        signal="dislike",
        weight=-1.0,
        created_at=same_time,
    )
    b = FeedbackEvent(
        id="fb-b",
        household_id="h1",
        recipe_id="tomato_egg",
        signal="like",
        weight=0.33333,
        created_at=same_time,
    )
    profile = derive_profile(
        "h1",
        [b, a],
        revision=2,
        weights=weights,
        updated_at=same_time,
    )
    assert profile.recipe_weights == {"tomato_egg": 0.3333}
    assert set(profile.signal_counts) == set(FEEDBACK_SIGNALS)