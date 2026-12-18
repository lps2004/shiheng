"""G35 multi-canteen and regional price configuration unit tests."""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from shiheng.canteen.catalog import load_canteen_catalog, load_canteen_catalogs
from shiheng.catalog.repository import default_fixture_dir
from shiheng.shared.errors import ValidationError

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_load_canteen_catalogs_exposes_three_synthetic_profiles() -> None:
    catalogs = load_canteen_catalogs()
    assert list(catalogs) == ["canteen-800", "canteen-500-east", "canteen-320-south"]

    default = catalogs["canteen-800"]
    assert default.canteen.region == "CN"
    assert default.region_label == "全国基准（合成）"
    assert default.canteen.diner_count == 800

    east = catalogs["canteen-500-east"]
    assert east.canteen.diner_count == 500
    assert east.canteen.region == "CN-SH"
    assert east.region_label == "华东示例区（合成）"

    south = catalogs["canteen-320-south"]
    assert south.canteen.diner_count == 320
    assert south.canteen.region == "CN-GD"
    assert south.region_label == "华南示例区（合成）"

    # The legacy single-catalog loader keeps returning the default fixture exactly.
    legacy = load_canteen_catalog()
    assert legacy.canteen == default.canteen
    assert legacy.facts() == default.facts()
    assert len(legacy.dishes) == 60


def test_region_price_index_applies_deterministically_without_mutating_base() -> None:
    catalogs = load_canteen_catalogs()
    default = catalogs["canteen-800"]
    east = catalogs["canteen-500-east"]
    south = catalogs["canteen-320-south"]

    assert default.prices["rice"].price_per_kg_cny == Decimal("6.0")
    assert east.prices["rice"].price_per_kg_cny == Decimal("6.4800")
    assert south.prices["rice"].price_per_kg_cny == Decimal("5.7000")
    assert east.prices["rice"].package_grams == default.prices["rice"].package_grams
    assert south.prices["rice"].supplier == default.prices["rice"].supplier

    default_facts = default.facts()
    east_facts = east.facts()
    south_facts = south.facts()
    dish_id = sorted(default_facts)[0]
    assert east_facts[dish_id].cost_millicents > default_facts[dish_id].cost_millicents
    assert south_facts[dish_id].cost_millicents < default_facts[dish_id].cost_millicents
    # Nutrition is region-independent; only the synthetic price index changes.
    assert (
        east_facts[dish_id].nutrition_per_serving
        == default_facts[dish_id].nutrition_per_serving
    )
    assert (
        south_facts[dish_id].nutrition_per_serving
        == default_facts[dish_id].nutrition_per_serving
    )


def _copy_canteen_dir(tmp_path: Path) -> Path:
    target = tmp_path / "canteen"
    shutil.copytree(_REPO_ROOT / "data" / "canteen", target)
    return target


def test_unknown_region_in_extra_profile_is_rejected(tmp_path: Path) -> None:
    canteen_dir = _copy_canteen_dir(tmp_path)
    extra_path = canteen_dir / "canteens.json"
    payload = json.loads(extra_path.read_text(encoding="utf-8"))
    payload[0]["region"] = "CN-UNKNOWN"
    extra_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValidationError, match="unknown region CN-UNKNOWN"):
        load_canteen_catalogs(canteen_dir=canteen_dir, fixture_dir=default_fixture_dir())


def test_duplicate_profile_id_is_rejected(tmp_path: Path) -> None:
    canteen_dir = _copy_canteen_dir(tmp_path)
    extra_path = canteen_dir / "canteens.json"
    payload = json.loads(extra_path.read_text(encoding="utf-8"))
    payload[0]["id"] = "canteen-800"
    extra_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValidationError, match="duplicate canteen id: canteen-800"):
        load_canteen_catalogs(canteen_dir=canteen_dir, fixture_dir=default_fixture_dir())


def test_legacy_single_canteen_dir_without_optional_files_remains_supported(
    tmp_path: Path,
) -> None:
    canteen_dir = _copy_canteen_dir(tmp_path)
    (canteen_dir / "canteens.json").unlink()
    (canteen_dir / "region_prices.json").unlink()

    catalogs = load_canteen_catalogs(
        canteen_dir=canteen_dir,
        fixture_dir=default_fixture_dir(),
    )
    assert list(catalogs) == ["canteen-800"]
    default = catalogs["canteen-800"]
    assert default.canteen.region == "CN"
    assert default.region_label == "全国基准（合成）"
    assert default.prices["rice"].price_per_kg_cny == Decimal("6.0")