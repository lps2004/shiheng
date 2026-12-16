from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from shiheng.canteen.models import (
    AppliedAdjustment,
    CanteenReport,
    ReportSummary,
)
from shiheng.infrastructure.canteen_report_repository import (
    SqlAlchemyCanteenReportRepository,
)
from shiheng.infrastructure.db import Database

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def temp_db_url(monkeypatch: pytest.MonkeyPatch) -> str:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-canteen-mig-", dir=Path("tests")))
    url = f"sqlite:///{temp_dir / 'migrated.db'}"
    monkeypatch.setenv("SHIHENG_DATABASE_URL", url)
    yield url
    shutil.rmtree(temp_dir, ignore_errors=True)


def _legacy_report() -> CanteenReport:
    return CanteenReport(
        id="creport-legacy",
        canteen_id="canteen-800",
        canteen_name="示例企业食堂（合成 800 人）",
        status="ok",
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
        data_version="canteen-fixture-2026.12",
        synthetic=True,
        solver_status="optimal",
        solve_ms=12,
        objective_millicents=0,
        summary=ReportSummary(
            days=28,
            diner_count=800,
            entries=1,
            unique_dishes=1,
            total_cost_cents=100,
            total_budget_cents=38_000_000,
            budget_utilization=0.001,
            per_diner_day_cost_cents=1,
            nutrition_checks=0,
            nutrition_passed=0,
            nutrition_pass_rate=1.0,
            capacity_checks=0,
            packaging_items=0,
            packaging_packs=0,
            packaging_cost_cents=0,
            waste_g=0.0,
            waste_rate=0.0,
        ),
        consistent=True,
    )


def test_migration_0009_adds_version_columns_preserves_legacy_rows_and_downgrades(
    temp_db_url: str,
) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    db_path = temp_db_url.removeprefix("sqlite:///")

    command.upgrade(config, "0008")
    legacy = _legacy_report()
    legacy_payload = legacy.model_dump(mode="json")
    for new_field in ("version", "parent_report_id", "adjustments", "parameters"):
        legacy_payload.pop(new_field, None)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "INSERT INTO canteen_reports "
            "(id, canteen_id, status, total_cost_cents, total_budget_cents, "
            "budget_utilization, nutrition_pass_rate, payload, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                legacy.id,
                legacy.canteen_id,
                legacy.status,
                100,
                38_000_000,
                0.001,
                1.0,
                json.dumps(legacy_payload, ensure_ascii=False),
                "2026-12-16 12:00:00.000000",
            ),
        )
        connection.commit()

    command.upgrade(config, "head")
    database = Database(temp_db_url)
    try:
        columns = {
            column["name"]
            for column in inspect(database.engine).get_columns("canteen_reports")
        }
        assert {"version", "parent_report_id"} <= columns
        indexes = {
            row["name"]
            for row in inspect(database.engine).get_indexes("canteen_reports")
        }
        assert "ix_canteen_reports_parent_report_id" in indexes

        with sqlite3.connect(db_path) as connection:
            row = connection.execute(
                "SELECT version, parent_report_id FROM canteen_reports WHERE id = ?",
                (legacy.id,),
            ).fetchone()
        assert row == (1, None)

        repository = SqlAlchemyCanteenReportRepository(database)
        loaded = repository.get(legacy.id)
        assert loaded is not None
        assert loaded.version == 1
        assert loaded.parent_report_id is None
        assert loaded.adjustments == []
        assert loaded.parameters is None
        summaries = repository.list_by_canteen(legacy.canteen_id)
        assert len(summaries) == 1
        assert summaries[0].version == 1
        assert summaries[0].parent_report_id is None

        derived = legacy.model_copy(
            update={
                "id": "creport-legacy-v2",
                "version": 2,
                "parent_report_id": legacy.id,
                "adjustments": [
                    AppliedAdjustment(
                        kind="budget",
                        target="total_budget",
                        before={"total_budget_cny": "380000.00"},
                        after={"total_budget_cny": "360000.00"},
                        summary="总预算 ¥380000.00 → ¥360000.00",
                    )
                ],
            }
        )
        repository.add(derived)
        reloaded = repository.get(derived.id)
        assert reloaded is not None
        assert reloaded.version == 2
        assert reloaded.parent_report_id == legacy.id
        assert reloaded.adjustments[0].kind == "budget"
    finally:
        database.dispose()

    command.downgrade(config, "0008")
    check = Database(temp_db_url)
    try:
        columns = {
            column["name"]
            for column in inspect(check.engine).get_columns("canteen_reports")
        }
        assert "version" not in columns
        assert "parent_report_id" not in columns
        with sqlite3.connect(db_path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM canteen_reports").fetchone()
        assert count == (2,)
    finally:
        check.dispose()

    command.upgrade(config, "head")
    final = Database(temp_db_url)
    try:
        columns = {
            column["name"]
            for column in inspect(final.engine).get_columns("canteen_reports")
        }
        assert {"version", "parent_report_id"} <= columns
    finally:
        final.dispose()