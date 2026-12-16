"""SQLAlchemy adapter for households derived from natural-language drafts."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from shiheng.application.ports import HouseholdRepository
from shiheng.catalog.models import Household
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import CustomHouseholdRow


class SqlAlchemyHouseholdRepository(HouseholdRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, household: Household, *, base_household_id: str) -> None:
        row = CustomHouseholdRow(
            id=household.id,
            base_household_id=base_household_id,
            name=household.name,
            payload=household.model_dump(mode="json"),
            created_at=datetime.now(UTC),
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def list_all(self) -> list[Household]:
        statement = select(CustomHouseholdRow).order_by(CustomHouseholdRow.created_at)
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [Household.model_validate(row.payload) for row in rows]