"""G25 migration proof: 0011 upgrade/downgrade and repository persistence."""

from __future__ import annotations

import base64
import json
import shutil
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from shiheng.ai.fake import FakeVisionClient
from shiheng.ai.vision import InventoryPhotoService
from shiheng.ai.vision_contracts import (
    ConfirmInventoryItem,
    ConfirmInventoryPhotoRequest,
    InventoryPhotoUpload,
)
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.inventory_photo_repository import (
    SqlAlchemyInventoryPhotoRepository,
)

ROOT = Path(__file__).resolve().parents[2]
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


@pytest.fixture()
def temp_db_url(monkeypatch: pytest.MonkeyPatch) -> str:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g25-mig-", dir=Path("tests")))
    url = f"sqlite:///{temp_dir / 'migrated.db'}"
    monkeypatch.setenv("SHIHENG_DATABASE_URL", url)
    yield url
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_migration_0011_upgrades_persists_and_downgrades_cleanly(
    temp_db_url: str,
) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))

    command.upgrade(config, "head")
    database = Database(temp_db_url)
    try:
        tables = set(inspect(database.engine).get_table_names())
        assert {"inventory_photo_drafts", "inventory_lots"} <= tables
        draft_indexes = {
            row["name"]
            for row in inspect(database.engine).get_indexes("inventory_photo_drafts")
        }
        assert {
            "ix_inventory_photo_drafts_household_id",
            "ix_inventory_photo_drafts_status",
            "ix_inventory_photo_drafts_image_sha256",
            "ix_inventory_photo_drafts_created_at",
        } <= draft_indexes
        lot_indexes = {
            row["name"] for row in inspect(database.engine).get_indexes("inventory_lots")
        }
        assert {
            "ix_inventory_lots_household_id",
            "ix_inventory_lots_draft_id",
            "ix_inventory_lots_food_id",
            "ix_inventory_lots_created_at",
        } <= lot_indexes

        catalog = Catalog.from_dir(default_fixture_dir())
        repo = SqlAlchemyInventoryPhotoRepository(database)
        service = InventoryPhotoService(
            catalog,
            repo,
            SqlAlchemyAIRunRepository(database),
            FakeVisionClient(
                [
                    json.dumps(
                        {
                            "items": [
                                {
                                    "food_id": "rice",
                                    "grams": 450,
                                    "confidence": 0.55,
                                }
                            ]
                        }
                    )
                ]
            ),
        )
        upload = InventoryPhotoUpload(
            filename="fridge.png",
            mime_type="image/png",
            image_base64=base64.b64encode(PNG_BYTES).decode("ascii"),
        )
        draft = service.analyze("h1", upload)
        assert service.list_drafts("h1") == [draft]
        assert repo.list_lots() == []

        confirmed = service.confirm(
            "h1",
            draft.id,
            ConfirmInventoryPhotoRequest(
                items=[
                    ConfirmInventoryItem(
                        food_id="rice",
                        grams=450,
                        acknowledge_low_confidence=True,
                    )
                ]
            ),
        )
        assert confirmed.draft.status == "confirmed"
        assert repo.get_draft(draft.id).status == "confirmed"  # type: ignore[union-attr]
        lots = repo.list_lots("h1")
        assert len(lots) == 1
        assert lots[0].draft_id == draft.id
        assert lots[0].food_id == "rice"
        assert lots[0].grams == 450

        restored_catalog = Catalog.from_dir(default_fixture_dir())
        restored = InventoryPhotoService(
            restored_catalog,
            repo,
            SqlAlchemyAIRunRepository(database),
            FakeVisionClient([]),
        )
        restored.load_persisted_inventory()
        assert len(restored_catalog.household("h1").inventory) == 26
        assert restored_catalog.household("h1").inventory[-1].grams == 450
    finally:
        database.dispose()

    command.downgrade(config, "0010")
    check = Database(temp_db_url)
    try:
        remaining = set(inspect(check.engine).get_table_names())
        assert "inventory_photo_drafts" not in remaining
        assert "inventory_lots" not in remaining
        assert "plans" in remaining
    finally:
        check.dispose()

    command.upgrade(config, "head")