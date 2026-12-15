"""SQLAlchemy adapter for the PlanRepository port."""

from __future__ import annotations

from sqlalchemy import select

from shiheng.application.ports import PlanRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import PlanRow
from shiheng.planning.models import Plan

_MAX_HISTORY = 100


class SqlAlchemyPlanRepository(PlanRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, plan: Plan) -> None:
        row = PlanRow(
            id=plan.id,
            household_id=plan.household_id,
            version=plan.version,
            parent_plan_id=plan.parent_plan_id,
            status=plan.status,
            total_cost_cents=plan.total_cost_cents,
            solve_ms=plan.solve_ms,
            payload=plan.model_dump(mode="json"),
            created_at=plan.created_at,
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def get(self, plan_id: str) -> Plan | None:
        with self._database.session() as session:
            row = session.get(PlanRow, plan_id)
            if row is None:
                return None
            return Plan.model_validate(row.payload)

    def list_by_household(self, household_id: str) -> list[Plan]:
        statement = (
            select(PlanRow)
            .where(PlanRow.household_id == household_id)
            .order_by(PlanRow.created_at.desc())
            .limit(_MAX_HISTORY)
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [Plan.model_validate(row.payload) for row in rows]