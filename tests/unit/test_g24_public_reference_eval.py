"""Unit tests for G24 public-reference calibration evidence."""

from __future__ import annotations

import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.evaluation.g24_public_reference_eval import (
    EVAL_VERSION,
    REFERENCE_PATH,
    FoodPricePoint,
    build_summary,
    load_reference_registry,
    normalize_food_price_cny_per_kg,
    run_evaluation,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_source_registry_has_traceable_evidence_and_known_fixture_foods() -> None:
    registry = load_reference_registry()
    catalog = load_canteen_catalog()
    assert registry.accessed_date == "2026-12-17"
    assert len(registry.sources) == 8
    counts: dict[str, int] = {}
    for source in registry.sources:
        counts[source.category] = counts.get(source.category, 0) + 1
    assert counts == {
        "procurement_price": 3,
        "menu_price": 2,
        "weighed_recipe": 2,
        "policy": 1,
    }
    assert len({source.id for source in registry.sources}) == 8
    for source in registry.sources:
        assert source.url.startswith(("http://", "https://"))
        assert source.title
        assert source.publisher
        assert source.published_date
        assert source.accessed_date == registry.accessed_date
        assert source.quote
        assert (
            source.food_prices
            or source.menu_prices
            or source.portion_ranges
            or source.policy_ratios
        )
        for point in source.food_prices:
            assert point.fixture_food_id in catalog.prices


def test_food_price_normalization_and_fixture_comparison() -> None:
    assert normalize_food_price_cny_per_kg(
        FoodPricePoint(
            label="jin",
            fixture_food_id="rice",
            amount=Decimal("2.30"),
            unit="cny_per_jin",
        )
    ) == Decimal("4.60")
    assert normalize_food_price_cny_per_kg(
        FoodPricePoint(
            label="500g",
            fixture_food_id="rice",
            amount=Decimal("2.6"),
            unit="cny_per_500g",
        )
    ) == Decimal("5.2")
    assert normalize_food_price_cny_per_kg(
        FoodPricePoint(
            label="bag",
            fixture_food_id="noodles",
            amount=Decimal("95"),
            unit="cny_per_package",
            package_kg=Decimal("25"),
        )
    ) == Decimal("3.8")

    summary = build_summary(load_reference_registry(), load_canteen_catalog())
    comparisons = summary["food_price_comparisons"]
    rows = {row["fixture_food_id"]: row for row in comparisons["rows"]}
    assert comparisons["mapped_foods"] == 16
    assert comparisons["within_half_to_3x_count"] == 16
    assert comparisons["all_within_half_to_3x"] is True
    assert comparisons["min_factor"] == 0.8333
    assert comparisons["max_factor"] == 2.7778
    assert rows["rice"] == {
        "fixture_food_id": "rice",
        "fixture_price_cny_per_kg": 6.0,
        "public_min_cny_per_kg": 4.6,
        "public_max_cny_per_kg": 5.2,
        "points_count": 3,
        "sources": ["S01", "S02"],
        "factor_low": 1.1538,
        "factor_high": 1.3043,
        "within_half_to_3x": True,
    }
    assert rows["beef"]["public_min_cny_per_kg"] == 65.6
    assert rows["beef"]["public_max_cny_per_kg"] == 72.8
    assert rows["beef"]["points_count"] == 5
    assert rows["pork_loin"]["sources"] == ["S01", "S02", "S03"]
    assert rows["egg"]["fixture_price_cny_per_kg"] == 12.0
    assert all(row["within_half_to_3x"] for row in rows.values())


def test_menu_cost_budget_and_portion_context() -> None:
    summary = build_summary(load_reference_registry(), load_canteen_catalog())
    assert summary["eval_version"] == EVAL_VERSION
    menu = summary["menu_price_context"]
    assert menu["public"]["free_items"] == ["午晚餐免费汤"]
    assert menu["public"]["all_day_min_cny"] == 0.3
    assert menu["public"]["all_day_max_cny"] == 20.0
    assert menu["public"]["non_breakfast_min_cny"] == 1.0
    assert menu["public"]["non_breakfast_max_cny"] == 20.0
    assert menu["fixture"] == {
        "fixture_dish_raw_cost_min_cny": 0.36,
        "fixture_dish_raw_cost_median_cny": 2.22,
        "fixture_dish_raw_cost_max_cny": 10.75,
        "dishes_count": 60,
    }
    budget = summary["budget_context"]
    assert budget["daily_budget_per_diner_cny"] == 16.96
    assert budget["meal_cap_sum_cny"] == 17.5
    assert budget["policy_ingredient_share_floor"] == 0.65
    assert budget["implied_daily_revenue_floor_avg_cny"] == 26.1
    assert budget["implied_daily_revenue_floor_cap_cny"] == 26.92

    portions = summary["portion_overlap"]
    rows = {row["category"]: row for row in portions["rows"]}
    assert portions["categories_count"] == 6
    assert portions["overlap_count"] == 5
    assert rows["grain"]["overlap"] is True
    assert rows["grain"]["overlap_grams"] == [25.0, 100.0]
    assert rows["meat_fish"]["overlap"] is True
    assert rows["vegetable"]["overlap"] is True
    assert rows["dairy"]["overlap"] is True
    assert rows["tofu"]["overlap"] is False
    assert rows["tofu"]["overlap_grams"] is None
    assert rows["tofu"]["fixture_min_grams"] == 80.0
    assert rows["tofu"]["public_max_grams"] == 50.0


def test_evaluation_does_not_mutate_fixture_or_sources() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    paths = [
        *sorted((repo_root / "data" / "canteen").glob("*.json")),
        repo_root / "data" / "fixtures" / "foods.json",
        repo_root / "data" / "fixtures" / "prices.json",
        REFERENCE_PATH,
    ]
    before = {path: _sha256(path) for path in paths}
    summary = run_evaluation()
    after = {path: _sha256(path) for path in paths}
    assert before == after
    assert summary["fixture"] == {
        "canteen_id": "canteen-800",
        "data_version": "canteen-fixture-2026.12",
        "synthetic": True,
    }
    assert summary["invariants"]["passed"] is True
    assert len(summary["caveats"]) == 5


def test_cli_evidence_files_are_deterministic_and_manifested(tmp_path: Path) -> None:
    first = run_evaluation(out_dir=tmp_path)
    summary_bytes = (tmp_path / "summary.json").read_bytes()
    csv_text = (tmp_path / "food_price_comparisons.csv").read_text(encoding="utf-8")
    second = run_evaluation(out_dir=tmp_path)
    assert first == second
    assert summary_bytes == (tmp_path / "summary.json").read_bytes()
    assert csv_text == (tmp_path / "food_price_comparisons.csv").read_text(
        encoding="utf-8"
    )
    with (tmp_path / "food_price_comparisons.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 16
    assert {row["fixture_food_id"] for row in rows} >= {"rice", "beef", "tofu"}
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["eval_version"] == EVAL_VERSION
    assert manifest["inputs"][REFERENCE_PATH.name]["sha256"] == _sha256(REFERENCE_PATH)
    for name in ("summary.json", "food_price_comparisons.csv"):
        assert manifest["files"][name]["sha256"] == _sha256(tmp_path / name)
        assert manifest["files"][name]["bytes"] == (tmp_path / name).stat().st_size


def test_unknown_fixture_food_is_rejected(tmp_path: Path) -> None:
    payload = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    payload["sources"][0]["food_prices"][0]["fixture_food_id"] = "flour"
    bad_path = tmp_path / "bad_sources.json"
    bad_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown fixture food 'flour'"):
        run_evaluation(registry_path=bad_path)