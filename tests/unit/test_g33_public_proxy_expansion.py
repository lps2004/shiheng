"""G33 unit proof for expanded temporary public proxies."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from shiheng.evaluation import g33_public_proxy_expansion as g33
from shiheng.evaluation.g33_public_proxy_expansion import (
    DEFAULT_CANTEEN_PATH,
    DEFAULT_G12_PATH,
    DEFAULT_HOUSEHOLD_PATH,
    DEFAULT_HUMAN_REVIEW_PATH,
    DEFAULT_SOURCES_PATH,
    DIMENSIONS,
    UPSTREAM_REPORT_PATHS,
    compute_foodnextdb_metrics,
    compute_latvia_metrics,
    compute_olio_metrics,
    compute_summeval_metrics,
    load_canteen_proxy,
    load_expansion_sources,
    load_g12_proxy,
    load_household_proxy,
    load_human_review_proxy,
    prepare_household_proxy,
    prepare_human_review_proxy,
    run_g33_evaluation,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REFERENCE_DIR = REPO_ROOT / "data" / "reference"


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_g33_sources_registry_and_reference_pack_boundaries_are_valid() -> None:
    sources = load_expansion_sources()
    assert sources["proxy_datasets_count"] == 5
    assert sources["used_dataset_ids"] == [
        "foodnextdb_ewr_2025",
        "latvia_school_plate_waste_2023",
        "olio_food_sharing_2020",
        "orr_goossens_2024_corporate_canteen",
        "summeval_human_annotations",
    ]
    assert sources["considered_not_used_ids"] == [
        "flic_canteen_leftovers_dataset",
        "foodnextdb_full_research_archive",
        "mealrec_meal_interactions",
        "uk_worksite_cafeteria_rct_858509",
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
    assert sources["gaps"]["enterprise_canteen_history_cost_field_reduction"][
        "g31_existing_proxy_dataset_ids"
    ] == ["principato_2023_industrial_canteen"]
    assert sources["gaps"]["human_review_g26_g28"][
        "g31_existing_proxy_dataset_ids"
    ] == ["january_food_benchmark"]
    assert sources["gaps"]["g12_human_ratings"][
        "g31_existing_proxy_dataset_ids"
    ] == ["ragtruth", "healthclbench"]
    assert sources["gaps"]["real_household_feedback_share"][
        "g31_existing_proxy_dataset_ids"
    ] == ["food_com_recipe_interactions"]

    canteen = load_canteen_proxy()
    assert canteen["proxy_status"] == "temporary_proxy_in_use_until_enterprise_data"
    assert canteen["real_data_status"] == "pending"
    latvia = canteen["latvia_field_experiment"]
    assert latvia["doi"] == "https://doi.org/10.5281/zenodo.18441715"
    assert latvia["license"] == "CC BY 4.0"
    assert latvia["files"]["workbook"]["name"] == "Plate_waste_december_2023.xlsx"
    summary = latvia["summary"]
    assert summary["schools_count"] == 4
    assert summary["meal_observations"] == 5751
    assert summary["overall"] == {
        "students": 5751,
        "food_served_g": 1699820.5,
        "plate_waste_g": 262308.5,
        "food_served_kg": 1699.821,
        "plate_waste_kg": 262.308,
        "waste_percent": 15.43,
        "waste_per_student_g": 45.61,
    }
    assert summary["by_grade_group"]["grades_1_4"] == {
        "students": 3329,
        "food_served_g": 981403.0,
        "plate_waste_g": 164761.5,
        "food_served_kg": 981.403,
        "plate_waste_kg": 164.762,
        "waste_percent": 16.79,
        "waste_per_student_g": 49.49,
    }
    assert summary["by_grade_group"]["grades_5_7"] == {
        "students": 2422,
        "food_served_g": 718417.5,
        "plate_waste_g": 97547.0,
        "food_served_kg": 718.418,
        "plate_waste_kg": 97.547,
        "waste_percent": 13.58,
        "waste_per_student_g": 40.28,
    }
    assert summary["school_ranges"] == {
        "waste_percent_min": 12.71,
        "waste_percent_max": 17.56,
        "waste_per_student_g_min": 38.83,
        "waste_per_student_g_max": 52.77,
    }
    assert summary["source_validation_status"] == (
        "computed_ratios_used_with_discrepancies_logged"
    )
    assert summary["source_validation_notes"] == [
        "School 2.grades_1_4.waste_per_student_g given 80.40 != computed 57.81; "
        "computed value used",
        "School 2.grades_5_7.waste_per_student_g given 36.84 != computed 44.05; "
        "computed value used",
    ]
    school2 = next(item for item in summary["schools"] if item["school_id"] == "School 2")
    assert school2["groups"]["grades_1_4"]["waste_per_student_g"] == 57.81
    assert school2["groups"]["grades_5_7"]["waste_per_student_g"] == 44.05
    corporate = canteen["corporate_canteen_case_study"]
    assert corporate["doi"] == "https://doi.org/10.3390/su16020785"
    assert corporate["reported"] == {
        "canteens": 2,
        "people_served_per_day_up_to": 1800,
        "duration_months": 6,
        "actions_count": 7,
        "food_waste_reduction_percent": 46.0,
        "food_waste_preserved_kg_min": 343.0,
        "nutrition_preserved_kcal_min": 450000.0,
        "net_economic_savings_eur_min": 15500.0,
        "co2eq_avoided_tonnes_min": 31.0,
        "pef_savings_mpt": 213.0,
    }
    assert corporate["derived"] == {
        "economic_savings_eur_per_kg_preserved_min": 45.19,
        "kcal_preserved_per_kg_min": 1311.95,
    }

    g12 = load_g12_proxy()
    assert g12["proxy_status"] == "temporary_proxy_in_use_until_human_ratings"
    assert g12["real_data_status"] == "pending"
    g12_metrics = g12["metrics"]
    assert g12_metrics["counts"]["examples"] == 1600
    assert g12_metrics["counts"]["unique_articles"] == 100
    assert g12_metrics["counts"]["model_count"] == 16
    assert g12_metrics["counts"]["annotators_per_example"] == {
        "expert": 3,
        "turker": 5,
        "total": 8,
    }
    assert g12_metrics["counts"]["dimension_ratings"] == {
        "expert": 19200,
        "turker": 32000,
        "total": 51200,
    }
    overall = g12_metrics["overall"]
    assert overall["expert_mean"] == 4.13
    assert overall["turker_mean"] == 3.83
    assert overall["crowd_minus_expert_mean"] == -0.31
    assert overall["total_dimension_ratings"] == 51200
    assert overall["mean_abs_example_group_mean_gap"] == 1.05
    assert overall["pairwise_agreement"] == {
        "expert": {
            "pairs": 19200,
            "exact_rate_percent": 60.41,
            "within_one_rate_percent": 88.41,
        },
        "turker": {
            "pairs": 64000,
            "exact_rate_percent": 65.61,
            "within_one_rate_percent": 87.93,
        },
    }
    assert overall["expert_distribution"] == {
        "1": 608,
        "2": 1605,
        "3": 3147,
        "4": 3149,
        "5": 10691,
    }
    assert overall["turker_distribution"] == {
        "1": 422,
        "2": 2132,
        "3": 8059,
        "4": 13378,
        "5": 8009,
    }
    assert {
        dimension: (
            g12_metrics["dimensions"][dimension]["expert"]["mean"],
            g12_metrics["dimensions"][dimension]["turker"]["mean"],
            g12_metrics["dimensions"][dimension]["crowd_minus_expert_mean"],
        )
        for dimension in DIMENSIONS
    } == {
        "coherence": (3.41, 3.81, 0.4),
        "consistency": (4.66, 3.82, -0.84),
        "fluency": (4.67, 3.72, -0.96),
        "relevance": (3.78, 3.95, 0.18),
    }
    assert g12["scope_note"].startswith("SummEval provides 1,600")
    assert "not five-dimension" in g12["usage_boundary"]

    human_review = load_human_review_proxy()
    assert human_review["proxy_status"] == (
        "temporary_proxy_in_use_until_human_review"
    )
    assert human_review["real_data_status"] == "pending"
    assert human_review["dataset_scale"] == {
        "images": 9263,
        "nutrition_experts": 7,
        "expert_annotations": "50000+",
        "categories": 10,
        "subcategories": 62,
        "cooking_styles": 9,
        "source_participants": 100,
        "days_per_participant": 14,
    }
    human_metrics = human_review["metrics"]
    assert human_metrics["best_model_by_average"] == {
        "model": "Gemini",
        "average_ewr": 70.16,
    }
    assert human_metrics["worst_model_by_average"] == {
        "model": "DeepSeek",
        "average_ewr": 34.04,
    }
    assert human_metrics["mean_average_ewr_all_models"] == 56.02
    assert human_metrics["best_model_ewr_gap_percent"] == {
        "category": 14.21,
        "category_subcategory": 25.31,
        "category_subcategory_cooking_style": 50.0,
        "average": 29.84,
    }
    assert human_metrics["single_vs_multi_product_best_model"] == {
        "model": "Gemini",
        "single_product_ewr": 94.52,
        "multi_product_ewr": 82.18,
        "average_ewr": 88.35,
        "single_product_gap_percent": 5.48,
        "multi_product_gap_percent": 17.82,
        "average_gap_percent": 11.65,
    }
    assert human_metrics["human_correction_rate"] is None
    assert human_metrics["correction_flags_available"] is False

    household = load_household_proxy()
    assert household["proxy_status"] == (
        "temporary_proxy_in_use_until_real_household_data"
    )
    assert household["real_data_status"] == "pending"
    household_metrics = household["metrics"]
    assert household_metrics["reported"]["food_listings_min"] == 170000
    assert household_metrics["reported"]["active_users_min"] == 30000
    assert household_metrics["reported"]["collection_rate_percent"] == 60.0
    assert household_metrics["reported"]["food_diverted_tonnes"] == 91.0
    assert household_metrics["derived"] == {
        "months": 19,
        "listings_per_month_min": 8947.37,
        "listings_per_active_user_min": 5.67,
        "estimated_collected_listings_min": 102000,
        "kg_diverted_per_listing_approx": 0.535,
        "retail_value_gbp_per_listing_low": 4.24,
        "retail_value_gbp_per_listing_high": 4.41,
        "kg_diverted_per_month_approx": 4789.47,
    }
    assert household_metrics["share_link_events_for_shiheng"] is None
    assert household_metrics["household_feedback_metric_for_shiheng"] is None


def test_g33_latvian_metrics_compute_and_discrepancy_handling() -> None:
    school: dict[str, Any] = {
        "school_id": "S1",
        "groups": {
            "grades_1_4": {
                "students": 100,
                "food_served_g": 1000,
                "plate_waste_g": 100,
                "waste_percent": 10,
                "waste_per_student_g": 1,
            },
            "grades_5_7": {
                "students": 50,
                "food_served_g": 500,
                "plate_waste_g": 50,
                "waste_percent": 10,
                "waste_per_student_g": 1,
            },
        },
        "total": {
            "students": 150,
            "food_served_g": 1500,
            "plate_waste_g": 150,
            "waste_percent": 10,
            "waste_per_student_g": 1,
        },
    }
    metrics = compute_latvia_metrics([school])
    assert metrics["overall"] == {
        "students": 150,
        "food_served_g": 1500.0,
        "plate_waste_g": 150.0,
        "food_served_kg": 1.5,
        "plate_waste_kg": 0.15,
        "waste_percent": 10.0,
        "waste_per_student_g": 1.0,
    }
    assert metrics["by_grade_group"]["grades_1_4"] == {
        "students": 100,
        "food_served_g": 1000.0,
        "plate_waste_g": 100.0,
        "food_served_kg": 1.0,
        "plate_waste_kg": 0.1,
        "waste_percent": 10.0,
        "waste_per_student_g": 1.0,
    }
    assert metrics["by_grade_group"]["grades_5_7"] == {
        "students": 50,
        "food_served_g": 500.0,
        "plate_waste_g": 50.0,
        "food_served_kg": 0.5,
        "plate_waste_kg": 0.05,
        "waste_percent": 10.0,
        "waste_per_student_g": 1.0,
    }
    assert metrics["school_ranges"] == {
        "waste_percent_min": 10.0,
        "waste_percent_max": 10.0,
        "waste_per_student_g_min": 1.0,
        "waste_per_student_g_max": 1.0,
    }
    assert metrics["source_validation_status"] == "ok"
    assert metrics["source_validation_notes"] == []

    inconsistent = copy.deepcopy(school)
    inconsistent["groups"]["grades_1_4"]["waste_per_student_g"] = 9.99
    inconsistent_metrics = compute_latvia_metrics([inconsistent])
    assert inconsistent_metrics["source_validation_status"] == (
        "computed_ratios_used_with_discrepancies_logged"
    )
    assert inconsistent_metrics["source_validation_notes"] == [
        "S1.grades_1_4.waste_per_student_g given 9.99 != computed 1.00; "
        "computed value used"
    ]
    assert inconsistent_metrics["schools"][0]["groups"]["grades_1_4"][
        "waste_per_student_g"
    ] == 1.0

    bad_total = copy.deepcopy(school)
    bad_total["total"]["students"] = 151
    with pytest.raises(ValueError, match="not the sum of grade groups"):
        compute_latvia_metrics([bad_total])

    out_of_range = copy.deepcopy(school)
    out_of_range["groups"]["grades_1_4"]["plate_waste_g"] = 2000
    with pytest.raises(ValueError, match="served/waste grams out of range"):
        compute_latvia_metrics([out_of_range])


def _annotation(dimension_values: list[int]) -> list[dict[str, int]]:
    return [{dimension: value for dimension in DIMENSIONS} for value in dimension_values]


def test_g33_summeval_metrics_small_fixture_and_invalid_inputs() -> None:
    rows: list[dict[str, Any]] = [
        {
            "id": "a1",
            "model_id": "M1",
            "expert_annotations": _annotation([1, 2, 3]),
            "turker_annotations": _annotation([1, 1, 1, 1, 1]),
        },
        {
            "id": "a2",
            "model_id": "M2",
            "expert_annotations": _annotation([5, 5, 5]),
            "turker_annotations": _annotation([5, 4, 3, 2, 1]),
        },
    ]
    metrics = compute_summeval_metrics(rows)
    assert metrics["counts"] == {
        "examples": 2,
        "unique_articles": 2,
        "models": ["M1", "M2"],
        "model_count": 2,
        "annotators_per_example": {"expert": 3, "turker": 5, "total": 8},
        "dimensions": 4,
        "dimension_ratings": {"expert": 24, "turker": 40, "total": 64},
    }
    coherence = metrics["dimensions"]["coherence"]
    assert coherence["expert"] == {
        "n_ratings": 6,
        "mean": 3.5,
        "distribution": {"1": 1, "2": 1, "3": 1, "4": 0, "5": 3},
    }
    assert coherence["turker"] == {
        "n_ratings": 10,
        "mean": 2.0,
        "distribution": {"1": 6, "2": 1, "3": 1, "4": 1, "5": 1},
    }
    assert coherence["crowd_minus_expert_mean"] == -1.5
    assert coherence["mean_abs_example_group_mean_gap"] == 1.5
    assert coherence["pairwise_agreement"] == {
        "expert": {"pairs": 6, "exact_rate_percent": 50.0, "within_one_rate_percent": 83.33},
        "turker": {"pairs": 20, "exact_rate_percent": 50.0, "within_one_rate_percent": 70.0},
    }
    overall = metrics["overall"]
    assert overall["expert_n_ratings"] == 24
    assert overall["turker_n_ratings"] == 40
    assert overall["total_dimension_ratings"] == 64
    assert overall["expert_mean"] == 3.5
    assert overall["turker_mean"] == 2.0
    assert overall["crowd_minus_expert_mean"] == -1.5
    assert overall["mean_abs_example_group_mean_gap"] == 1.5
    assert overall["expert_distribution"] == {
        "1": 4,
        "2": 4,
        "3": 4,
        "4": 0,
        "5": 12,
    }
    assert overall["turker_distribution"] == {
        "1": 24,
        "2": 4,
        "3": 4,
        "4": 4,
        "5": 4,
    }
    assert overall["pairwise_agreement"] == {
        "expert": {
            "pairs": 24,
            "exact_rate_percent": 50.0,
            "within_one_rate_percent": 83.33,
        },
        "turker": {
            "pairs": 80,
            "exact_rate_percent": 50.0,
            "within_one_rate_percent": 70.0,
        },
    }

    bad_annotators = copy.deepcopy(rows)
    bad_annotators[0]["expert_annotations"] = _annotation([1, 2])
    with pytest.raises(ValueError, match="must contain 3 annotations"):
        compute_summeval_metrics(bad_annotators)

    bad_scale = copy.deepcopy(rows)
    bad_scale[0]["expert_annotations"][0]["coherence"] = 6
    with pytest.raises(ValueError, match=r"integer 1\.\.5"):
        compute_summeval_metrics(bad_scale)


def test_g33_foodnextdb_ewr_and_olio_derived_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metrics = compute_foodnextdb_metrics()
    assert metrics["best_model_by_average"] == {
        "model": "Gemini",
        "average_ewr": 70.16,
    }
    assert metrics["worst_model_by_average"] == {
        "model": "DeepSeek",
        "average_ewr": 34.04,
    }
    assert metrics["mean_average_ewr_all_models"] == 56.02
    assert metrics["best_model_ewr_gap_percent"] == {
        "category": 14.21,
        "category_subcategory": 25.31,
        "category_subcategory_cooking_style": 50.0,
        "average": 29.84,
    }
    assert metrics["single_vs_multi_product_best_model"] == {
        "model": "Gemini",
        "single_product_ewr": 94.52,
        "multi_product_ewr": 82.18,
        "average_ewr": 88.35,
        "single_product_gap_percent": 5.48,
        "multi_product_gap_percent": 17.82,
        "average_gap_percent": 11.65,
    }
    assert metrics["human_correction_rate"] is None
    assert metrics["correction_flags_available"] is False
    assert metrics["models"]["Gemini"]["group"] == "closed_source"
    assert metrics["models"]["LLaVA"]["group"] == "open_source"

    olio = compute_olio_metrics()
    assert olio["derived"] == {
        "months": 19,
        "listings_per_month_min": 8947.37,
        "listings_per_active_user_min": 5.67,
        "estimated_collected_listings_min": 102000,
        "kg_diverted_per_listing_approx": 0.535,
        "retail_value_gbp_per_listing_low": 4.24,
        "retail_value_gbp_per_listing_high": 4.41,
        "kg_diverted_per_month_approx": 4789.47,
    }
    assert olio["share_link_events_for_shiheng"] is None
    assert olio["household_feedback_metric_for_shiheng"] is None

    bad_table = copy.deepcopy(g33.FOODNEXTDB_EWR_TABLE)
    bad_table["Gemini"]["average"] = 1.0
    monkeypatch.setattr(g33, "FOODNEXTDB_EWR_TABLE", bad_table)
    with pytest.raises(ValueError, match="average inconsistent with levels"):
        compute_foodnextdb_metrics()


def test_g33_prepare_human_review_and_household_match_reference(
    tmp_path: Path,
) -> None:
    human_out = tmp_path / "human_review.json"
    human_payload = prepare_human_review_proxy(
        out_path=human_out, accessed_date="2026-12-18"
    )
    assert human_payload == _read_json(DEFAULT_HUMAN_REVIEW_PATH)
    assert _read_json(human_out) == _read_json(DEFAULT_HUMAN_REVIEW_PATH)

    household_out = tmp_path / "household.json"
    household_payload = prepare_household_proxy(
        out_path=household_out, accessed_date="2026-12-18"
    )
    assert household_payload == _read_json(DEFAULT_HOUSEHOLD_PATH)
    assert _read_json(household_out) == _read_json(DEFAULT_HOUSEHOLD_PATH)


def test_g33_run_report_manifest_and_upstream_untouched(tmp_path: Path) -> None:
    upstream_before = {
        name: _sha256(path) for name, path in UPSTREAM_REPORT_PATHS.items()
    }
    summary = run_g33_evaluation(
        out_dir=tmp_path, generated_at="2026-12-18T00:00:00+00:00"
    )
    assert summary["eval_version"] == "p1-public-proxy-expansion-v1"
    assert summary["report_schema_version"] == "g33-public-proxy-expansion-v1"
    assert summary["generated_at"] == "2026-12-18T00:00:00+00:00"
    assert summary["public_proxy_sources"]["used_dataset_ids"] == [
        "foodnextdb_ewr_2025",
        "latvia_school_plate_waste_2023",
        "olio_food_sharing_2020",
        "orr_goossens_2024_corporate_canteen",
        "summeval_human_annotations",
    ]
    assert set(summary["gaps"]) == {
        "enterprise_canteen_history_cost_field_reduction",
        "human_review_g26_g28",
        "g12_human_ratings",
        "real_household_feedback_share",
    }
    for gap in summary["gaps"].values():
        assert gap["real_data_status"] == "pending"
        assert gap["status"].startswith("temporary_proxy_in_use_until_")
        assert gap["g31_existing_proxy_dataset_ids"]
        assert gap["g33_added_proxy_dataset_ids"]
    canteen_gap = summary["gaps"][
        "enterprise_canteen_history_cost_field_reduction"
    ]
    assert canteen_gap["g33_added_proxy_dataset_ids"] == [
        "latvia_school_plate_waste_2023",
        "orr_goossens_2024_corporate_canteen",
    ]
    assert canteen_gap["evidence"]["latvia_field_experiment_overall"][
        "waste_percent"
    ] == 15.43
    assert canteen_gap["evidence"]["latvia_source_validation_status"] == (
        "computed_ratios_used_with_discrepancies_logged"
    )
    assert len(canteen_gap["evidence"]["latvia_source_validation_notes"]) == 2
    assert canteen_gap["evidence"]["corporate_case_study_derived"][
        "economic_savings_eur_per_kg_preserved_min"
    ] == 45.19
    human_gap = summary["gaps"]["human_review_g26_g28"]
    assert human_gap["evidence"]["human_correction_rate"] is None
    assert human_gap["evidence"]["best_model_ewr_gap_percent"]["average"] == 29.84
    g12_gap = summary["gaps"]["g12_human_ratings"]
    assert g12_gap["evidence"]["real_human_calibration"] == {
        "status": "awaiting_human_ratings",
        "overall_spearman": None,
        "overall_passed": None,
    }
    assert g12_gap["evidence"]["overall"]["total_dimension_ratings"] == 51200
    household_gap = summary["gaps"]["real_household_feedback_share"]
    assert household_gap["evidence"]["share_link_events_for_shiheng"] is None
    assert household_gap["evidence"]["household_feedback_metric_for_shiheng"] is None

    upstream_after = {
        name: _sha256(path) for name, path in UPSTREAM_REPORT_PATHS.items()
    }
    assert upstream_after == upstream_before
    for name, fingerprint in summary["upstream_reports"].items():
        assert fingerprint["sha256"] == upstream_before[name]
        assert fingerprint["path"] == UPSTREAM_REPORT_PATHS[name].relative_to(
            REPO_ROOT
        ).as_posix()

    summary_path = tmp_path / "summary.json"
    manifest_path = tmp_path / "manifest.json"
    assert _read_json(summary_path) == summary
    manifest = _read_json(manifest_path)
    assert manifest["files"]["summary.json"]["sha256"] == _sha256(summary_path)
    assert manifest["upstream_reports"] == summary["upstream_reports"]
    for name, fingerprint in manifest["inputs"].items():
        assert fingerprint["sha256"] == _sha256(REFERENCE_DIR / name)


def test_g33_cli_run_entrypoint_writes_report(tmp_path: Path) -> None:
    exit_code = g33.main(["run", "--out-dir", str(tmp_path)])
    assert exit_code == 0
    summary = _read_json(tmp_path / "summary.json")
    assert summary["eval_version"] == "p1-public-proxy-expansion-v1"
    assert (tmp_path / "manifest.json").exists()


@pytest.mark.parametrize(
    ("path", "loader"),
    [
        (DEFAULT_CANTEEN_PATH, load_canteen_proxy),
        (DEFAULT_G12_PATH, load_g12_proxy),
        (DEFAULT_HUMAN_REVIEW_PATH, load_human_review_proxy),
        (DEFAULT_HOUSEHOLD_PATH, load_household_proxy),
    ],
)
def test_g33_proxy_loaders_reject_non_pending_real_status(
    tmp_path: Path, path: Path, loader: Any
) -> None:
    payload = _read_json(path)
    payload["real_data_status"] = "complete"
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="real_data_status"):
        loader(tampered)


def test_g33_sources_loader_rejects_non_pending_gap(tmp_path: Path) -> None:
    payload = _read_json(DEFAULT_SOURCES_PATH)
    payload["gaps"][0]["real_data_status"] = "complete"
    tampered = tmp_path / "sources.json"
    tampered.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="real_data_status must stay 'pending'"):
        load_expansion_sources(tampered)