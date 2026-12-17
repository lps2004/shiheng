"""SQLAlchemy adapter for photo-inventory drafts and confirmed lots."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from shiheng.ai.vision_contracts import (
    InventoryLotRecord,
    InventoryPhotoDraft,
)
from shiheng.application.ports import InventoryPhotoRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import InventoryLotRow, InventoryPhotoDraftRow


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _draft_values(draft: InventoryPhotoDraft) -> dict[str, object]:
    return {
        "status": draft.status,
        "payload": draft.model_dump(mode="json"),
        "resolved_at": draft.resolved_at,
    }


class SqlAlchemyInventoryPhotoRepository(InventoryPhotoRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def add_draft(self, draft: InventoryPhotoDraft) -> None:
        row = InventoryPhotoDraftRow(
            id=draft.id,
            household_id=draft.household_id,
            status=draft.status,
            provider=draft.provider,
            model=draft.model,
            prompt_version=draft.prompt_version,
            image_sha256=draft.image_sha256,
            image_mime=draft.image_mime,
            image_bytes=draft.image_bytes,
            payload=draft.model_dump(mode="json"),
            created_at=draft.created_at,
            resolved_at=draft.resolved_at,
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def get_draft(self, draft_id: str) -> InventoryPhotoDraft | None:
        with self._database.session() as session:
            row = session.get(InventoryPhotoDraftRow, draft_id)
            if row is None:
                return None
            return InventoryPhotoDraft.model_validate(row.payload)

    def list_drafts(self, household_id: str) -> list[InventoryPhotoDraft]:
        statement = (
            select(InventoryPhotoDraftRow)
            .where(InventoryPhotoDraftRow.household_id == household_id)
            .order_by(
                InventoryPhotoDraftRow.created_at.desc(),
                InventoryPhotoDraftRow.id.desc(),
            )
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [InventoryPhotoDraft.model_validate(row.payload) for row in rows]

    def discard_draft(self, draft: InventoryPhotoDraft) -> bool:
        with self._database.session() as session:
            row = session.get(InventoryPhotoDraftRow, draft.id)
            if row is None or row.status != "awaiting_confirmation":
                return False
            for key, value in _draft_values(draft).items():
                setattr(row, key, value)
            session.commit()
            return True

    def confirm_draft(
        self,
        draft: InventoryPhotoDraft,
        lots: list[InventoryLotRecord],
    ) -> bool:
        with self._database.session() as session:
            row = session.get(InventoryPhotoDraftRow, draft.id)
            if row is None or row.status != "awaiting_confirmation":
                return False
            for lot in lots:
                session.add(
                    InventoryLotRow(
                        id=lot.id,
                        household_id=lot.household_id,
                        draft_id=lot.draft_id,
                        food_id=lot.food_id,
                        name=lot.name,
                        grams=lot.grams,
                        expires_in_days=lot.expires_in_days,
                        source=lot.source,
                        created_at=lot.created_at,
                    )
                )
            for key, value in _draft_values(draft).items():
                setattr(row, key, value)
            session.commit()
            return True

    def list_lots(self, household_id: str | None = None) -> list[InventoryLotRecord]:
        statement = select(InventoryLotRow).order_by(
            InventoryLotRow.created_at, InventoryLotRow.id
        )
        if household_id is not None:
            statement = statement.where(InventoryLotRow.household_id == household_id)
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [
            InventoryLotRecord(
                id=row.id,
                household_id=row.household_id,
                draft_id=row.draft_id,
                food_id=row.food_id,
                name=row.name,
                grams=row.grams,
                expires_in_days=row.expires_in_days,
                source="photo",
                created_at=_as_utc(row.created_at),
            )
            for row in rows
        ]