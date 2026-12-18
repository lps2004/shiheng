"""G31 unit proof for the temporary public-proxy pack."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from shiheng.evaluation.g31_public_proxy_pack import (
    CANTEEN_SCHEMA_VERSION,
    DEFAULT_CANTEEN_PATH,
    DEFAULT_G12_PATH,
    DEFAULT_HOUSEHOLD_PATH,
    DEFAULT_HUMAN_REVIEW_PATH,
    DEFAULT_SOURCES_PATH,
    EVAL_VERSION,
    G12_SCHEMA_VERSION,
    HOUSEHOLD_SCHEMA_VERSION,
    HUMAN_REVIEW_SCHEMA_VERSION,
    REPORT_SCHEMA_VERSION,
    collect_original_report_status,
    compute_canteen_metrics,
    compute_g12_metrics,
    compute_household_metrics,
    load_canteen_proxy,
    load_g12_proxy,
    load_household_proxy,
    load_human_review_proxy,
    load_public_proxy_sources,
    prepare_jfb_proxy,
    run_g31_evaluation,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_g31_reference_pack_and_temporary_boundaries_are_valid() -> None:
    sources = load_public_proxy_sources()
    assert sources["proxy_datasets_count"] == 5
    assert sources["used_dataset_ids"] == [
        "food_com_recipe_interactions",
        "healthclbench",
        "january_food_benchmark",
        "principato_2023_industrial_canteen",
        "ragtruth",
    ]
    assert sources["considered_not_used_ids"] == [
        "foodsense",
        "sciencebdb_photo_coded_food_waste",
        "wiley_supporting_information_s2_raw_xlsx",
    ]
    assert set(sources["gaps"]) == {
        "enterprise_canteen_history_cost_field_reduction",
        "human_review_g26_g28",
        "g12_human_ratings",
        "real_household_feedback_share",
    }
    assert all(
        gap["proxy_status"].startswith("temporary_proxy_in_use_until_")
        and gap["real_data_status"] == "pending"
        for gap in sources["gaps"].values()
    )

    canteen = load_canteen_proxy()
    assert canteen["evidence_kind"] == "published_aggregate_only"
    assert canteen["raw_data_access"]["supporting_information_s2_xlsx"] == (
        "http_403_blocked_not_downloaded"
    )
    assert canteen["real_data_status"] == "pending"
    assert canteen["derived_metrics"] == {
        "daily_waste_reduction_2019_vs_2018_percent": 18.33,
        "daily_waste_reduction_2019_vs_baseline_percent": 38.96,
        "waste_to_sales_relative_reduction_dec_2019_vs_baseline_percent": 79.31,
        "plate_waste_per_cover_reduction_percent": 55.32,
        "preparation_waste_per_cover_reduction_percent": 70.75,
        "illustrative_daily_meal_sales_eur": 2450.0,
        "illustrative_daily_waste_cost_baseline_eur": 71.05,
        "illustrative_daily_waste_cost_dec_2019_eur": 14.7,
        "illustrative_daily_waste_cost_reduction_eur": 56.35,
        "illustrative_relative_cost_reduction_percent": 79.31,
    }

    human_review = load_human_review_proxy()
    assert human_review["license"].startswith("MIT")
    assert human_review["proxy_status"] == "temporary_proxy_in_use_until_human_review"
    assert human_review["human_correction_rate"] is None
    summary = human_review["summary"]
    assert summary["dataset_rows"] == 1000
    assert summary["human_validated_images"] == 1000
    assert summary["human_validated_rate"] == 1.0
    assert summary["image_id_unique_count"] == 1000
    assert summary["meal_name_unique_count"] == 831
    assert summary["num_ingredients"]["mean"] == 5.05
    assert summary["num_ingredients"]["median"] == 5.0
    assert summary["total_calories"]["mean"] == 480.01
    assert summary["ingredient_mentions"] == 5052
    assert summary["unique_ingredient_names"] == 877
    assert summary["top_ingredients"][0] == {"name": "olive oil", "count": 136}
    assert summary["correction_flags_available"] is False
    assert summary["human_correction_rate"] is None

    g12 = load_g12_proxy()
    assert g12["real_human_calibration"] == {
        "status": "awaiting_human_ratings",
        "overall_spearman": None,
        "overall_passed": None,
    }
    ragtruth = g12["ragtruth"]
    assert ragtruth["license"] == "MIT"
    assert ragtruth["counts"] == {
        "total": 2700,
        "hallucinated": 943,
        "evident_conflict": 469,
        "baseless_info": 638,
        "both_types": 164,
        "quality": {"good": 2675, "incorrect_refusal": 24, "truncated": 1},
        "by_task": {
            "Data2txt": {"total": 900, "hallucinated": 579},
            "QA": {"total": 900, "hallucinated": 160},
            "Summary": {"total": 900, "hallucinated": 204},
        },
    }
    assert ragtruth["derived"] == {
        "human_hallucination_rate_percent": 34.93,
        "by_task_hallucination": {
            "Data2txt": {
                "total": 900,
                "hallucinated": 579,
                "hallucination_rate_percent": 64.33,
            },
            "QA": {
                "total": 900,
                "hallucinated": 160,
                "hallucination_rate_percent": 17.78,
            },
            "Summary": {
                "total": 900,
                "hallucinated": 204,
                "hallucination_rate_percent": 22.67,
            },
        },
    }
    health = g12["healthclbench"]
    assert health["license"] == "CC BY-NC-SA 4.0"
    assert health["counts"]["cases"] == 1103
    assert health["counts"]["clusters"] == 328
    assert health["counts"]["rubric_items"] == 4931
    assert health["counts"]["levels"] == {"P0": 1028, "P1": 3648, "P2": 255}
    assert health["counts"]["types"] == {"positive": 3741, "negative": 1190}
    assert health["reported_by_dataset_card"] == {
        "medical_team_size": 70,
        "quality_control_sample_percent": 25,
        "acceptance_sample_percent": 10,
    }
    assert health["derived"]["negative_criteria_rate_percent"] == 24.13

    household = load_household_proxy()
    assert household["proxy_status"] == (
        "temporary_proxy_in_use_until_real_household_data"
    )
    assert household["counts"]["interactions"] == 698901
    assert household["counts"]["unique_users"] == 25076
    assert household["counts"]["unique_recipes"] == 160901
    assert household["counts"]["rating_distribution"] == {
        "0": 16957,
        "1": 3341,
        "2": 6852,
        "3": 25781,
        "4": 127402,
        "5": 518568,
    }
    assert household["derived"] == {
        "valid_rating_count": 681944,
        "no_star_rating_count": 16957,
        "positive_4_5_count": 645970,
        "five_star_count": 518568,
        "valid_rating_mean_recomputed": 4.688,
        "positive_4_5_rate_percent": 94.72,
        "five_star_rate_percent": 76.04,
        "no_star_rating_row_rate_percent": 2.43,
        "share_usage_events": None,
    }
    assert household["share_usage_events"] is None


def test_g31_derived_metric_rules_and_inconsistent_counts_fail_closed() -> None:
    canteen_metrics = compute_canteen_metrics(
        {
            "meals_served_per_day_approx": 100,
            "approximate_cost_per_meal_eur": 10,
            "baseline_daily_waste_kg_approx": 100,
            "year_2018_average_daily_waste_kg": 80,
            "year_2019_average_daily_waste_kg": 40,
            "waste_percent_of_sales_baseline": 4.0,
            "waste_percent_of_sales_dec_2018": 2.0,
            "waste_percent_of_sales_dec_2019": 1.0,
            "plate_waste_kg_per_cover_2018_with_baseline": 0.05,
            "plate_waste_kg_per_cover_2019": 0.02,
            "preparation_waste_kg_per_cover_2018_with_baseline": 0.04,
            "preparation_waste_kg_per_cover_2019": 0.01,
        }
    )
    assert canteen_metrics == {
        "daily_waste_reduction_2019_vs_2018_percent": 50.0,
        "daily_waste_reduction_2019_vs_baseline_percent": 60.0,
        "waste_to_sales_relative_reduction_dec_2019_vs_baseline_percent": 75.0,
        "plate_waste_per_cover_reduction_percent": 60.0,
        "preparation_waste_per_cover_reduction_percent": 75.0,
        "illustrative_daily_meal_sales_eur": 1000.0,
        "illustrative_daily_waste_cost_baseline_eur": 40.0,
        "illustrative_daily_waste_cost_dec_2019_eur": 10.0,
        "illustrative_daily_waste_cost_reduction_eur": 30.0,
        "illustrative_relative_cost_reduction_percent": 75.0,
    }
    with pytest.raises(ValueError, match="decrease"):
        compute_canteen_metrics(
            {
                "meals_served_per_day_approx": 100,
                "approximate_cost_per_meal_eur": 10,
                "baseline_daily_waste_kg_approx": 100,
                "year_2018_average_daily_waste_kg": 40,
                "year_2019_average_daily_waste_kg": 60,
                "waste_percent_of_sales_baseline": 4.0,
                "waste_percent_of_sales_dec_2018": 2.0,
                "waste_percent_of_sales_dec_2019": 1.0,
                "plate_waste_kg_per_cover_2018_with_baseline": 0.05,
                "plate_waste_kg_per_cover_2019": 0.02,
                "preparation_waste_kg_per_cover_2018_with_baseline": 0.04,
                "preparation_waste_kg_per_cover_2019": 0.01,
            }
        )

    g12_metrics = compute_g12_metrics(
        {
            "total": 10,
            "hallucinated": 6,
            "evident_conflict": 4,
            "baseless_info": 3,
            "both_types": 1,
            "quality": {"good": 9, "truncated": 1},
            "by_task": {
                "QA": {"total": 5, "hallucinated": 3},
                "Summary": {"total": 5, "hallucinated": 3},
            },
        },
        {
            "rubric_items": 5,
            "levels": {"P0": 1, "P1": 3, "P2": 1},
            "types": {"positive": 4, "negative": 1},
        },
    )
    assert g12_metrics["ragtruth"]["human_hallucination_rate_percent"] == 60.0
    assert g12_metrics["ragtruth"]["by_task_hallucination"]["QA"] == {
        "total": 5,
        "hallucinated": 3,
        "hallucination_rate_percent": 60.0,
    }
    assert g12_metrics["healthclbench"]["criteria_level_share_percent"] == {
        "P0": 20.0,
        "P1": 60.0,
        "P2": 20.0,
    }
    assert g12_metrics["healthclbench"]["negative_criteria_rate_percent"] == 20.0
    with pytest.raises(ValueError, match="overlap"):
        compute_g12_metrics(
            {
                "total": 10,
                "hallucinated": 5,
                "evident_conflict": 4,
                "baseless_info": 3,
                "both_types": 1,
                "quality": {"good": 10},
                "by_task": {"QA": {"total": 10, "hallucinated": 5}},
            },
            {
                "rubric_items": 5,
                "levels": {"P0": 1, "P1": 3, "P2": 1},
                "types": {"positive": 4, "negative": 1},
            },
        )

    household_metrics = compute_household_metrics(
        {
            "interactions": 10,
            "rating_distribution": {
                "0": 2,
                "1": 1,
                "2": 1,
                "3": 1,
                "4": 2,
                "5": 3,
            },
        }
    )
    assert household_metrics == {
        "valid_rating_count": 8,
        "no_star_rating_count": 2,
        "positive_4_5_count": 5,
        "five_star_count": 3,
        "valid_rating_mean_recomputed": 3.625,
        "positive_4_5_rate_percent": 62.5,
        "five_star_rate_percent": 37.5,
        "no_star_rating_row_rate_percent": 20.0,
        "share_usage_events": None,
    }
    with pytest.raises(ValueError, match="sum to interactions"):
        compute_household_metrics(
            {"interactions": 9, "rating_distribution": {str(i): 1 for i in range(6)}}
        )


def test_g31_validation_rejects_real_claims(tmp_path: Path) -> None:
    canteen = _read_json(DEFAULT_CANTEEN_PATH)
    canteen["real_data_status"] = "completed"
    canteen_path = tmp_path / "canteen.json"
    canteen_path.write_text(json.dumps(canteen, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="pending"):
        load_canteen_proxy(canteen_path)

    sources = _read_json(DEFAULT_SOURCES_PATH)
    sources["gaps"][0]["proxy_status"] = "real_enterprise_baseline_completed"
    sources_path = tmp_path / "sources.json"
    sources_path.write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="temporary_proxy_in_use_until_"):
        load_public_proxy_sources(sources_path)

    human = _read_json(DEFAULT_HUMAN_REVIEW_PATH)
    human["summary"]["human_correction_rate"] = 0.2
    human_path = tmp_path / "human.json"
    human_path.write_text(json.dumps(human, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="correction rate"):
        load_human_review_proxy(human_path)

    g12 = _read_json(DEFAULT_G12_PATH)
    g12["real_data_status"] = "human_rated"
    g12_path = tmp_path / "g12.json"
    g12_path.write_text(json.dumps(g12, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="pending"):
        load_g12_proxy(g12_path)

    household = _read_json(DEFAULT_HOUSEHOLD_PATH)
    household["proxy_status"] = "real_household_completed"
    household_path = tmp_path / "household.json"
    household_path.write_text(
        json.dumps(household, ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="temporary"):
        load_household_proxy(household_path)

    fake_root = tmp_path / "repo"
    g12_dir = fake_root / "eval" / "reports" / "g12"
    g26_dir = fake_root / "eval" / "reports" / "g26"
    g28_dir = fake_root / "eval" / "reports" / "g28"
    for folder in (g12_dir, g26_dir, g28_dir):
        folder.mkdir(parents=True)
    (g12_dir / "judge_calibration.json").write_text(
        json.dumps(
            {
                "status": "awaiting_human_ratings",
                "overall": {"spearman": None, "passed": None},
            }
        ),
        encoding="utf-8",
    )
    for folder in (g26_dir, g28_dir):
        (folder / "summary.json").write_text(
            json.dumps(
                {
                    "human_correction": {
                        "status": "pending",
                        "human_correction_rate": None,
                    },
                    "quantity_metrics": {"status": "not_evaluated", "mape": None},
                }
            ),
            encoding="utf-8",
        )
    snapshot = collect_original_report_status(fake_root)
    assert snapshot["all_pending"] is True
    (g12_dir / "judge_calibration.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "overall": {"spearman": 0.8, "passed": True},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="awaiting_human_ratings"):
        collect_original_report_status(fake_root)


def test_g31_run_writes_summary_manifest_and_keeps_original_reports_untouched(
    tmp_path: Path,
) -> None:
    original_paths = [
        REPO_ROOT / "eval" / "reports" / "g12" / "judge_calibration.json",
        REPO_ROOT / "eval" / "reports" / "g26" / "summary.json",
        REPO_ROOT / "eval" / "reports" / "g28" / "summary.json",
    ]
    before_hashes = {
        path: hashlib.sha256(path.read_bytes()).hexdigest() for path in original_paths
    }
    out_dir = tmp_path / "g31-report"
    summary = run_g31_evaluation(out_dir=out_dir)
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert summary["temporary_proxy_policy"]["real_data_replacement_required"] is True
    assert summary["invariants"]["passed"] is True
    assert summary["invariants"]["existing_g12_g26_g28_reports_remain_pending"] is True
    assert summary["existing_reports_status"]["g12"]["status"] == (
        "awaiting_human_ratings"
    )
    assert summary["existing_reports_status"]["g12"]["overall_spearman"] is None
    assert summary["existing_reports_status"]["g26"]["human_correction_rate"] is None
    assert summary["existing_reports_status"]["g28"]["human_correction_rate"] is None
    assert summary["gaps"]["human_review_g26_g28"]["human_correction_rate"] is None
    assert summary["gaps"]["human_review_g26_g28"]["summary"][
        "human_correction_rate"
    ] is None
    assert summary["gaps"]["g12_human_ratings"]["real_human_calibration"] == {
        "status": "awaiting_human_ratings",
        "overall_spearman": None,
        "overall_passed": None,
    }
    assert summary["gaps"]["real_household_feedback_share"]["share_usage_events"] is None
    for gap in summary["real_data_gaps"].values():
        if "status" in gap:
            assert gap["status"] in {"pending", "unchanged"}
    assert summary["real_data_gaps"]["enterprise_canteen_history_cost_field_reduction"][
        "status"
    ] == "pending"
    assert summary["real_data_gaps"]["human_review_g26_g28"]["status"] == "pending"
    assert summary["real_data_gaps"]["g12_human_ratings"]["status"] == "pending"
    assert summary["real_data_gaps"]["real_household_feedback_share"]["status"] == (
        "pending"
    )

    summary_path = out_dir / "summary.json"
    manifest_path = out_dir / "manifest.json"
    assert summary_path.exists() and manifest_path.exists()
    manifest = _read_json(manifest_path)
    assert manifest["eval_version"] == EVAL_VERSION
    assert manifest["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert "g31_public_proxy_pack run" in manifest["command"]
    assert manifest["files"]["summary.json"] == {
        "sha256": hashlib.sha256(summary_path.read_bytes()).hexdigest(),
        "bytes": summary_path.stat().st_size,
    }
    assert set(manifest["inputs"]) == {
        "g31_public_proxy_sources.json",
        "g31_canteen_history_cost_proxy.json",
        "g31_human_review_proxy.json",
        "g31_g12_human_rating_proxy.json",
        "g31_household_feedback_proxy.json",
    }
    assert all(
        hashlib.sha256(path.read_bytes()).hexdigest() == digest
        for path, digest in before_hashes.items()
    )
    for key, path in zip(("g12", "g26", "g28"), original_paths, strict=True):
        assert (
            summary["existing_reports_status"][key]["sha256"]
            == before_hashes[path]
        )


def test_g31_prepare_jfb_parses_double_encoded_ingredient_names(tmp_path: Path) -> None:
    csv_path = tmp_path / "jfb.csv"
    fieldnames = [
        "image_id",
        "image_filename",
        "meal_name",
        "ingredients_list",
        "ingredient_names",
        "num_ingredients",
        "total_calories",
        "total_carbs",
        "total_protein",
        "total_fat",
    ]
    rows = [
        {
            "image_id": "x1",
            "image_filename": "x1.jpg",
            "meal_name": "Egg Rice",
            "ingredients_list": "[]",
            "ingredient_names": json.dumps(json.dumps(["Egg", "Rice"])),
            "num_ingredients": "2",
            "total_calories": "200",
            "total_carbs": "20",
            "total_protein": "10",
            "total_fat": "5",
        },
        {
            "image_id": "x2",
            "image_filename": "x2.jpg",
            "meal_name": "Salad",
            "ingredients_list": "[]",
            "ingredient_names": json.dumps(["lettuce", "tomato"]),
            "num_ingredients": "2",
            "total_calories": "100",
            "total_carbs": "5",
            "total_protein": "2",
            "total_fat": "6",
        },
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    out_path = tmp_path / "human.json"
    payload = prepare_jfb_proxy(csv_path=csv_path, out_path=out_path)
    assert payload["schema_version"] == HUMAN_REVIEW_SCHEMA_VERSION
    assert payload["summary"]["dataset_rows"] == 2
    assert payload["summary"]["human_validated_images"] == 2
    assert payload["summary"]["human_validated_rate"] == 1.0
    assert payload["summary"]["ingredient_mentions"] == 4
    assert payload["summary"]["unique_ingredient_names"] == 4
    assert payload["summary"]["top_ingredients"] == [
        {"name": "egg", "count": 1},
        {"name": "rice", "count": 1},
        {"name": "lettuce", "count": 1},
        {"name": "tomato", "count": 1},
    ]
    assert payload["summary"]["human_correction_rate"] is None
    assert _read_json(out_path)["schema_version"] == HUMAN_REVIEW_SCHEMA_VERSION
    assert DEFAULT_SOURCES_PATH.name == "g31_public_proxy_sources.json"
    assert DEFAULT_CANTEEN_PATH.name == "g31_canteen_history_cost_proxy.json"
    assert DEFAULT_HUMAN_REVIEW_PATH.name == "g31_human_review_proxy.json"
    assert DEFAULT_G12_PATH.name == "g31_g12_human_rating_proxy.json"
    assert DEFAULT_HOUSEHOLD_PATH.name == "g31_household_feedback_proxy.json"
    assert CANTEEN_SCHEMA_VERSION == "g31-canteen-history-cost-proxy-v1"
    assert G12_SCHEMA_VERSION == "g31-g12-human-rating-proxy-v1"
    assert HOUSEHOLD_SCHEMA_VERSION == "g31-household-feedback-proxy-v1"