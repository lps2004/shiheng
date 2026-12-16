"""SQLAlchemy adapter for canteen reports (P0 report-only persistence)."""

from __future__ import annotations

from typing import Literal, cast

from sqlalchemy import select

from shiheng.canteen.models import (
    CanteenReport,
    CanteenReportSummary,
)
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import CanteenReportRow

_MAX_HISTORY = 100


class SqlAlchemyCanteenReportRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, report: CanteenReport) -> None:
        summary = report.summary
        row = CanteenReportRow(
            id=report.id,
            canteen_id=report.canteen_id,
            status=report.status,
            version=report.version,
            parent_report_id=report.parent_report_id,
            total_cost_cents=summary.total_cost_cents if summary else None,
            total_budget_cents=summary.total_budget_cents if summary else None,
            budget_utilization=summary.budget_utilization if summary else None,
            nutrition_pass_rate=summary.nutrition_pass_rate if summary else None,
            payload=report.model_dump(mode="json"),
            created_at=report.created_at,
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def get(self, report_id: str) -> CanteenReport | None:
        with self._database.session() as session:
            row = session.get(CanteenReportRow, report_id)
            if row is None:
                return None
            return CanteenReport.model_validate(row.payload)

    def list_by_canteen(self, canteen_id: str) -> list[CanteenReportSummary]:
        statement = (
            select(CanteenReportRow)
            .where(CanteenReportRow.canteen_id == canteen_id)
            .order_by(CanteenReportRow.created_at.desc())
            .limit(_MAX_HISTORY)
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [
            CanteenReportSummary(
                id=row.id,
                canteen_id=row.canteen_id,
                status=cast(Literal["ok", "infeasible", "unknown"], row.status),
                created_at=row.created_at,
                version=row.version,
                parent_report_id=row.parent_report_id,
                total_cost_cents=row.total_cost_cents,
                total_budget_cents=row.total_budget_cents,
                budget_utilization=row.budget_utilization,
                nutrition_pass_rate=row.nutrition_pass_rate,
            )
            for row in rows
        ]