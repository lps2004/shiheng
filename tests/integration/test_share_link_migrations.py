from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from shiheng.application.share_service import PlanShareService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.share_link_repository import SqlAlchemyShareLinkRepository
from shiheng.planning.solver import plan_week

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def temp_db_url(monkeypatch: pytest.MonkeyPatch) -> str:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-share-mig-", dir=Path("tests")))
    url = f"sqlite:///{temp_dir / 'migrated.db'}"
    monkeypatch.setenv("SHIHENG_DATABASE_URL", url)
    yield url
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_migration_0007_upgrades_using_real_schema_and_downgrades(
    temp_db_url: str, catalog: Catalog
) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))

    command.upgrade(config, "head")
    database = Database(temp_db_url)
    try:
        inspector = inspect(database.engine)
        tables = set(inspector.get_table_names())
        assert {"plan_share_links", "preference_profiles", "feedback_events"} <= tables
        indexes = {
            str(row["name"]): row for row in inspector.get_indexes("plan_share_links")
        }
        assert {
            "ix_plan_share_links_household_id",
            "ix_plan_share_links_plan_id",
            "ix_plan_share_links_created_at",
            "ix_plan_share_links_token_hash",
        } <= set(indexes)
        assert indexes["ix_plan_share_links_token_hash"]["unique"] == 1

        plan_repository = SqlAlchemyPlanRepository(database)
        plan = plan_week(catalog, "h1", time_limit_s=4.0, workers=1)
        plan_repository.add(plan)
        service = PlanShareService(
            catalog,
            plan_repository,
            SqlAlchemyShareLinkRepository(database),
        )
        created = service.create(plan.id)
        assert created.link.status == "active"
        assert service.resolve_public(created.token).plan_version == 1
        assert service.revoke("h1", created.link.id).status == "revoked"
    finally:
        database.dispose()

    command.downgrade(config, "0006")
    check = Database(temp_db_url)
    try:
        remaining = set(inspect(check.engine).get_table_names())
        assert "plan_share_links" not in remaining
        assert "preference_profiles" in remaining
        assert "feedback_events" in remaining
        assert "plans" in remaining
    finally:
        check.dispose()

    command.upgrade(config, "head")