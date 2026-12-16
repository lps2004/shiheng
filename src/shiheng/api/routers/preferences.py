"""Explicit household feedback and structured preference profile endpoints (P1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import (
    FeedbackEvent,
    FeedbackRequest,
    FeedbackResponse,
    PreferenceProfile,
)
from shiheng.api.deps import get_preference

router = APIRouter(prefix="/api/v1", tags=["preferences"])


@router.post(
    "/households/{household_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_feedback(
    household_id: str,
    payload: FeedbackRequest,
    preference: Annotated[PreferenceService, Depends(get_preference)],
) -> FeedbackResponse:
    return preference.add_feedback(household_id, payload)


@router.get("/households/{household_id}/feedback", response_model=list[FeedbackEvent])
def list_feedback(
    household_id: str,
    preference: Annotated[PreferenceService, Depends(get_preference)],
) -> list[FeedbackEvent]:
    return preference.list_events(household_id)


@router.delete(
    "/households/{household_id}/feedback/{event_id}",
    response_model=PreferenceProfile,
)
def delete_feedback(
    household_id: str,
    event_id: str,
    preference: Annotated[PreferenceService, Depends(get_preference)],
) -> PreferenceProfile:
    return preference.delete_feedback(household_id, event_id)


@router.get(
    "/households/{household_id}/preference-profile",
    response_model=PreferenceProfile,
)
def get_preference_profile(
    household_id: str,
    preference: Annotated[PreferenceService, Depends(get_preference)],
) -> PreferenceProfile:
    return preference.get_profile(household_id)


@router.delete(
    "/households/{household_id}/preference-profile",
    response_model=PreferenceProfile,
)
def clear_preference_profile(
    household_id: str,
    preference: Annotated[PreferenceService, Depends(get_preference)],
) -> PreferenceProfile:
    return preference.clear_profile(household_id)