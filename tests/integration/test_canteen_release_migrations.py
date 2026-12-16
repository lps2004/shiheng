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

from shiheng.canteen.models import CanteenReport, ReportSummary
from shiheng.infrastructure.canteen_report_repository import (
    SqlAlchemyCanteenReportRepository,
)
from shiheng.infrastructure.db import Database

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def temp_db_url(monkeypatch: pytest.MonkeyPatch) -> str:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g20-mig-", dir=Path("tests")))
    url = f"sqlite:///{temp_dir / 'migrated.db'}"
    monkeypatch.setenv("SHIHENG_DATABASE_URL", url)
    yield url
    shutil.rmtree(temp_dir, ignore_errors=True)


def _legacy_report() -> CanteenReport:
    return CanteenReport(
        id="creport-release-legacy",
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


def test_migration_0010_adds_publication_columns_preserves_payload_and_downgrades(
    temp_db_url: str,
) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    db_path = temp_db_url.removeprefix("sqlite:///")

    command.upgrade(config, "0009")
    legacy = _legacy_report()
    legacy_payload = legacy.model_dump(mode="json")
    for new_field in ("published_at", "locked", "publication_note"):
        legacy_payload.pop(new_field, None)
    payload_text = json.dumps(legacy_payload, ensure_ascii=False, sort_keys=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "INSERT INTO canteen_reports "
            "(id, canteen_id, status, version, parent_report_id, total_cost_cents, "
            "total_budget_cents, budget_utilization, nutrition_pass_rate, payload, "
            "created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                legacy.id,
                legacy.canteen_id,
                legacy.status,
                1,
                None,
                100,
                38_000_000,
                0.001,
                1.0,
                payload_text,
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
        assert {"published_at", "publication_note"} <= columns

        repository = SqlAlchemyCanteenReportRepository(database)
        loaded = repository.get(legacy.id)
        assert loaded is not None
        assert loaded.locked is False
        assert loaded.published_at is None
        assert loaded.publication_note is None
        summaries = repository.list_by_canteen(legacy.canteen_id)
        assert len(summaries) == 1
        assert summaries[0].locked is False
        assert summaries[0].published_at is None
        assert summaries[0].publication_note is None

        published_at = datetime(2026, 12, 16, 15, 30, tzinfo=UTC)
        assert repository.publish(legacy.id, published_at=published_at, note="归档") is True
        assert repository.publish(
            legacy.id,
            published_at=datetime(2026, 12, 17, 15, 30, tzinfo=UTC),
            note="覆盖",
        ) is False
        with sqlite3.connect(db_path) as connection:
            row = connection.execute(
                "SELECT published_at, publication_note, payload FROM canteen_reports "
                "WHERE id = ?",
                (legacy.id,),
            ).fetchone()
        assert row is not None
        assert row[0] is not None
        assert row[1] == "归档"
        assert row[2] == payload_text
        reloaded = repository.get(legacy.id)
        assert reloaded is not None
        assert reloaded.locked is True
        assert reloaded.published_at == published_at
        assert reloaded.published_at is not None
        assert reloaded.published_at.tzinfo is not None
        assert reloaded.publication_note == "归档"
    finally:
        database.dispose()

    command.downgrade(config, "0009")
    check = Database(temp_db_url)
    try:
        columns = {
            column["name"]
            for column in inspect(check.engine).get_columns("canteen_reports")
        }
        assert "published_at" not in columns
        assert "publication_note" not in columns
        with sqlite3.connect(db_path) as connection:
            row = connection.execute(
                "SELECT COUNT(*), payload FROM canteen_reports WHERE id = ?",
                (legacy.id,),
            ).fetchone()
        assert row is not None
        assert int(row[0]) == 1
        assert row[1] == payload_text
    finally:
        check.dispose()

    command.upgrade(config, "head")
    final = Database(temp_db_url)
    try:
        columns = {
            column["name"]
            for column in inspect(final.engine).get_columns("canteen_reports")
        }
        assert {"published_at", "publication_note"} <= columns
        repository = SqlAlchemyCanteenReportRepository(final)
        after_roundtrip = repository.get(legacy.id)
        assert after_roundtrip is not None
        assert after_roundtrip.locked is False
        assert after_roundtrip.publication_note is None
        assert after_roundtrip.published_at is None
    finally:
        final.dispose()