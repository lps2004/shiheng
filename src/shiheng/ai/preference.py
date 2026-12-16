"""Structured, explicit-only preference memory (P1 FR-AI-12 / FR-H-15).

Design boundaries:

- Only explicit feedback on known recipes is accepted (``like`` / ``dislike`` /
  ``too_troublesome``); there is no free text, demographic or health input and
  no LLM inference step.
- Every mutation appends/deletes ``feedback_events`` and rewrites the derived
  ``preference_profiles`` snapshot in the same repository transaction.
- The profile is household-visible and deletable; the plan solver consumes the
  recipe weights as a *soft* objective term only. Hard constraints, budget and
  the independent verifier remain authoritative.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from shiheng.ai.preference_contracts import (
    FEEDBACK_SIGNALS,
    PREFERENCE_SCHEMA_VERSION,
    FeedbackEvent,
    FeedbackRequest,
    FeedbackResponse,
    PreferenceProfile,
    PreferenceWeights,
)
from shiheng.application.ports import PreferenceRepository
from shiheng.catalog.repository import Catalog
from shiheng.shared.errors import NotFoundError, ValidationError


def derive_profile(
    household_id: str,
    events: list[FeedbackEvent],
    *,
    revision: int,
    weights: PreferenceWeights,
    updated_at: datetime | None,
) -> PreferenceProfile:
    """Derive a deterministic profile from explicit feedback events.

    The latest event per recipe wins (change-your-mind semantics); older events
    remain in the audit list and in ``signal_counts`` / ``total_events``.
    """

    ordered = sorted(events, key=lambda event: (event.created_at, event.id))
    latest_by_recipe: dict[str, FeedbackEvent] = {}
    signal_counts: dict[str, int] = {signal: 0 for signal in FEEDBACK_SIGNALS}
    for event in ordered:
        latest_by_recipe[event.recipe_id] = event
        signal_counts[event.signal] += 1
    recipe_weights = {
        recipe_id: round(latest_by_recipe[recipe_id].weight, 4)
        for recipe_id in sorted(latest_by_recipe)
    }
    return PreferenceProfile(
        household_id=household_id,
        schema_version=PREFERENCE_SCHEMA_VERSION,
        revision=revision,
        recipe_weights=recipe_weights,
        signal_counts=signal_counts,
        total_events=len(ordered),
        source="explicit_feedback",
        sensitive_inference=False,
        signal_weights=weights.as_dict(),
        updated_at=updated_at,
    )


class PreferenceService:
    """Application-facing preference memory use cases."""

    def __init__(
        self,
        catalog: Catalog,
        repository: PreferenceRepository,
        *,
        weights: PreferenceWeights | None = None,
        preference_unit_cents: int = 50,
    ) -> None:
        if preference_unit_cents <= 0:
            raise ValidationError("preference_unit_cents must be positive")
        self._catalog = catalog
        self._repository = repository
        self._weights = weights or PreferenceWeights()
        self.preference_unit_cents = preference_unit_cents

    # ------------------------------------------------------------------ public
    def add_feedback(
        self,
        household_id: str,
        request: FeedbackRequest,
        *,
        now: datetime | None = None,
    ) -> FeedbackResponse:
        self._catalog.household(household_id)
        self._catalog.recipe(request.recipe_id)
        created_at = now or datetime.now(UTC)
        existing = self._repository.list_events(household_id)
        event = FeedbackEvent(
            id=f"fb-{uuid4().hex[:12]}",
            household_id=household_id,
            recipe_id=request.recipe_id,
            signal=request.signal,
            weight=self._weights.for_signal(request.signal),
            created_at=created_at,
        )
        current = self._repository.get_profile(household_id)
        revision = (current.revision if current is not None else 0) + 1
        profile = derive_profile(
            household_id,
            [*existing, event],
            revision=revision,
            weights=self._weights,
            updated_at=created_at,
        )
        self._repository.append_feedback(event, profile)
        return FeedbackResponse(event=event, profile=profile)

    def list_events(self, household_id: str) -> list[FeedbackEvent]:
        self._catalog.household(household_id)
        events = self._repository.list_events(household_id)
        return sorted(events, key=lambda event: (event.created_at, event.id), reverse=True)

    def get_profile(self, household_id: str) -> PreferenceProfile:
        self._catalog.household(household_id)
        return self._profile_or_empty(household_id)

    def delete_feedback(
        self,
        household_id: str,
        event_id: str,
        *,
        now: datetime | None = None,
    ) -> PreferenceProfile:
        self._catalog.household(household_id)
        events = self._repository.list_events(household_id)
        if not any(event.id == event_id for event in events):
            raise NotFoundError(f"unknown feedback event: {event_id}")
        remaining = [event for event in events if event.id != event_id]
        current = self._repository.get_profile(household_id)
        revision = (current.revision if current is not None else len(events)) + 1
        deleted_at = now or datetime.now(UTC)
        profile = derive_profile(
            household_id,
            remaining,
            revision=revision,
            weights=self._weights,
            updated_at=deleted_at,
        )
        if not self._repository.delete_feedback(household_id, event_id, profile):
            raise NotFoundError(f"unknown feedback event: {event_id}")
        return profile

    def clear_profile(self, household_id: str) -> PreferenceProfile:
        self._catalog.household(household_id)
        self._repository.clear_household(household_id)
        return derive_profile(
            household_id,
            [],
            revision=0,
            weights=self._weights,
            updated_at=None,
        )

    # ------------------------------------------------------- planning provider
    def recipe_weights_for(self, household_id: str) -> dict[str, float]:
        return dict(self.profile_for_household(household_id).recipe_weights)

    def profile_for_household(self, household_id: str) -> PreferenceProfile:
        self._catalog.household(household_id)
        return self._profile_or_empty(household_id)

    # ---------------------------------------------------------------- internal
    def _profile_or_empty(self, household_id: str) -> PreferenceProfile:
        stored = self._repository.get_profile(household_id)
        if stored is not None:
            return stored
        events = self._repository.list_events(household_id)
        if not events:
            return derive_profile(
                household_id,
                [],
                revision=0,
                weights=self._weights,
                updated_at=None,
            )
        latest = max(events, key=lambda event: (event.created_at, event.id))
        return derive_profile(
            household_id,
            events,
            revision=1,
            weights=self._weights,
            updated_at=latest.created_at,
        )