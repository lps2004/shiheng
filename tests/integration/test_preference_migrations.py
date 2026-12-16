from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import FeedbackRequest
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def temp_db_url(monkeypatch: pytest.MonkeyPatch) -> str:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-mig-", dir=Path("tests")))
    url = f"sqlite:///{temp_dir / 'migrated.db'}"
    monkeypatch.setenv("SHIHENG_DATABASE_URL", url)
    yield url
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_migration_0006_upgrades_using_real_schema_and_downgrades(
    temp_db_url: str, catalog: Catalog
) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))

    command.upgrade(config, "head")
    sqlite_path = temp_db_url.removeprefix("sqlite:///")
    database = Database(temp_db_url)
    try:
        tables = set(inspect(database.engine).get_table_names())
        assert {"preference_profiles", "feedback_events"} <= tables
        indexes = {
            row["name"]
            for row in inspect(database.engine).get_indexes("feedback_events")
        }
        assert {
            "ix_feedback_events_household_id",
            "ix_feedback_events_recipe_id",
            "ix_feedback_events_created_at",
        } <= indexes

        service = PreferenceService(
            catalog, SqlAlchemyPreferenceRepository(database)
        )
        created = service.add_feedback(
            "h1", FeedbackRequest(recipe_id="tomato_egg", signal="like")
        )
        assert created.profile.revision == 1
        assert service.get_profile("h1").recipe_weights == {"tomato_egg": 1.0}
    finally:
        database.dispose()

    command.downgrade(config, "0005")
    check = Database(temp_db_url)
    try:
        remaining = set(inspect(check.engine).get_table_names())
        assert "preference_profiles" not in remaining
        assert "feedback_events" not in remaining
        assert "plans" in remaining
    finally:
        check.dispose()
    assert Path(sqlite_path).exists()

    command.upgrade(config, "head")