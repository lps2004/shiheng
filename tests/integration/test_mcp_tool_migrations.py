from __future__ import annotations

import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from shiheng.ai.tools.contracts import ToolCallRecord
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.tool_audit_repository import SqlAlchemyToolAuditRepository

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def temp_db_url(monkeypatch: pytest.MonkeyPatch) -> str:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-mig-", dir=Path("tests")))
    url = f"sqlite:///{temp_dir / 'migrated.db'}"
    monkeypatch.setenv("SHIHENG_DATABASE_URL", url)
    yield url
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_migration_0008_upgrades_using_real_schema_and_downgrades(
    temp_db_url: str,
) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))

    command.upgrade(config, "head")
    database = Database(temp_db_url)
    try:
        tables = set(inspect(database.engine).get_table_names())
        assert "mcp_tool_calls" in tables
        indexes = {
            row["name"]
            for row in inspect(database.engine).get_indexes("mcp_tool_calls")
        }
        assert {
            "ix_mcp_tool_calls_tool_name",
            "ix_mcp_tool_calls_created_at",
        } <= indexes

        repository = SqlAlchemyToolAuditRepository(database)
        record = ToolCallRecord(
            id="mcp_migration_test",
            tool_name="list_households",
            arguments={},
            status="ok",
            latency_ms=3,
            result_summary={"count": 3},
            created_at=datetime(2026, 12, 16, 21, 0, tzinfo=UTC),
        )
        repository.add(record)
        loaded = repository.list_recent(limit=5)
        assert len(loaded) == 1
        assert loaded[0].id == record.id
        assert loaded[0].created_at == record.created_at
        assert loaded[0].result_summary == {"count": 3}
    finally:
        database.dispose()

    command.downgrade(config, "0007")
    check = Database(temp_db_url)
    try:
        remaining = set(inspect(check.engine).get_table_names())
        assert "mcp_tool_calls" not in remaining
        assert "plan_share_links" in remaining
        assert "plans" in remaining
    finally:
        check.dispose()

    command.upgrade(config, "head")