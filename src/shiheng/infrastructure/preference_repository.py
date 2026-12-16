"""SQLAlchemy adapter for explicit feedback events and derived profiles."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from shiheng.ai.preference_contracts import (
    FeedbackEvent,
    FeedbackSignal,
    PreferenceProfile,
)
from shiheng.application.ports import PreferenceRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import FeedbackEventRow, PreferenceProfileRow


def _as_utc(value: datetime) -> datetime:
    """SQLite drops tzinfo on read; restore the UTC instant we wrote."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _upsert_profile(session: Session, profile: PreferenceProfile) -> None:
    payload = profile.model_dump(mode="json")
    row = session.get(PreferenceProfileRow, profile.household_id)
    if row is None:
        session.add(
            PreferenceProfileRow(
                household_id=profile.household_id,
                schema_version=profile.schema_version,
                revision=profile.revision,
                payload=payload,
                updated_at=profile.updated_at,
            )
        )
        return
    row.schema_version = profile.schema_version
    row.revision = profile.revision
    row.payload = payload
    row.updated_at = profile.updated_at


class SqlAlchemyPreferenceRepository(PreferenceRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def append_feedback(self, event: FeedbackEvent, profile: PreferenceProfile) -> None:
        with self._database.session() as session:
            session.add(
                FeedbackEventRow(
                    id=event.id,
                    household_id=event.household_id,
                    recipe_id=event.recipe_id,
                    signal=event.signal,
                    weight=event.weight,
                    created_at=event.created_at,
                )
            )
            _upsert_profile(session, profile)
            session.commit()

    def list_events(self, household_id: str) -> list[FeedbackEvent]:
        statement = (
            select(FeedbackEventRow)
            .where(FeedbackEventRow.household_id == household_id)
            .order_by(FeedbackEventRow.created_at, FeedbackEventRow.id)
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [
            FeedbackEvent(
                id=row.id,
                household_id=row.household_id,
                recipe_id=row.recipe_id,
                signal=cast(FeedbackSignal, row.signal),
                weight=row.weight,
                created_at=_as_utc(row.created_at),
            )
            for row in rows
        ]

    def delete_feedback(
        self,
        household_id: str,
        event_id: str,
        profile: PreferenceProfile,
    ) -> bool:
        with self._database.session() as session:
            row = session.get(FeedbackEventRow, event_id)
            if row is None or row.household_id != household_id:
                return False
            session.delete(row)
            _upsert_profile(session, profile)
            session.commit()
            return True

    def clear_household(self, household_id: str) -> None:
        with self._database.session() as session:
            session.execute(
                delete(FeedbackEventRow).where(FeedbackEventRow.household_id == household_id)
            )
            profile_row = session.get(PreferenceProfileRow, household_id)
            if profile_row is not None:
                session.delete(profile_row)
            session.commit()

    def get_profile(self, household_id: str) -> PreferenceProfile | None:
        with self._database.session() as session:
            row = session.get(PreferenceProfileRow, household_id)
            if row is None:
                return None
            return PreferenceProfile.model_validate(row.payload)