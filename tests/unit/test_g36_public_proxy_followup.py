"""G36 unit proof for the follow-up public proxy pack."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from shiheng.evaluation.g36_public_proxy_followup import (
    DEFAULT_CANTEEN_PATH,
    DEFAULT_G12_PATH,
    DEFAULT_HOUSEHOLD_PATH,
    DEFAULT_HUMAN_REVIEW_PATH,
    DEFAULT_SOURCES_PATH,
    EVAL_VERSION,
    REPORT_SCHEMA_VERSION,
    REQUIRED_GAP_IDS,
    UPSTREAM_REPORT_PATHS,
    compute_canteen_metrics,
    compute_g12_metrics,
    compute_household_metrics,
    compute_human_review_metrics,
    load_canteen_proxy,
    load_followup_sources,
    load_g12_proxy,
    load_household_proxy,
    load_human_review_proxy,
    run_g36_evaluation,
)


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_g36_sources_registry_keeps_all_four_gaps_pending() -> None:
    sources = load_followup_sources()
    assert sources["proxy_datasets_count"] == 5
    assert sources["used_dataset_ids"] == [
        "foodsharing_de_platform_2025",
        "google_corporate_dining_social_norms_2025",
        "helpsteer2_human_ratings_2024",
        "myfoodrepo_273_human_corrections_2022",
        "uk_worksite_cafeteria_vegetarian_rct_2026",
    ]
    assert sources["considered_not_used_ids"] == [
        "flic_canteen_leftovers_dataset",
        "foodsharing_district_live_pages",
        "helpsteer2_raw_annotation_download",
    ]
    assert set(sources["gaps"]) == set(REQUIRED_GAP_IDS)
    assert all(
        gap["proxy_status"].startswith("temporary_proxy_in_use_until_")
        and gap["real_data_status"] == "pending"
        for gap in sources["gaps"].values()
    )
    assert sources["gaps"]["enterprise_canteen_history_cost_field_reduction"][
        "g36_added_proxy_dataset_ids"
    ] == [
        "google_corporate_dining_social_norms_2025",
        "uk_worksite_cafeteria_vegetarian_rct_2026",
    ]
    assert sources["gaps"]["human_review_g26_g28"][
        "g36_added_proxy_dataset_ids"
    ] == ["myfoodrepo_273_human_corrections_2022"]
    assert sources["gaps"]["g12_human_ratings"][
        "g36_added_proxy_dataset_ids"
    ] == ["helpsteer2_human_ratings_2024"]
    assert sources["gaps"]["real_household_feedback_share"][
        "g36_added_proxy_dataset_ids"
    ] == ["foodsharing_de_platform_2025"]


def test_g36_canteen_metrics_use_published_aggregates_without_cost_claim() -> None:
    canteen = load_canteen_proxy()
    assert canteen["proxy_status"] == (
        "temporary_proxy_in_use_until_enterprise_data"
    )
    assert canteen["real_data_status"] == "pending"
    metrics = compute_canteen_metrics()
    google = metrics["google_corporate_dining_2025"]
    assert google["reported"] == {
        "user_meals_scanned": 13150,
        "workplace_cafes": 6,
        "countries": 5,
        "average_waste_prevented_g_per_person": 11.8,
        "baseline_waste_per_person_g": 38.2,
        "reported_relative_prevention_percent": 31.0,
    }
    assert google["derived"] == {
        "waste_prevented_kg_total_approx": 155.17,
        "baseline_waste_kg_total_approx": 502.33,
        "ratio_based_prevention_percent": 30.89,
        "reported_prevention_percent": 31.0,
    }
    uk = metrics["uk_worksite_cafeteria_2026"]
    assert uk["reported"]["sites"] == 6
    assert uk["reported"]["duration_weeks"] == 7
    assert uk["reported"]["meal_sales"] == 26170
    assert uk["reported"]["site_weeks"] == 42
    assert uk["reported"]["food_waste_change_kg"] == -8.25
    assert uk["reported"]["food_waste_ci_low_kg"] == -48.38
    assert uk["reported"]["food_waste_ci_high_kg"] == 31.87
    assert uk["reported"]["revenue_change_gbp"] == -98.43
    assert uk["derived"] == {
        "meals_per_site_week": 623.1,
        "revenue_ci_crosses_zero": True,
        "food_waste_ci_crosses_zero": True,
        "food_waste_cost_ci_crosses_zero": True,
    }
    assert any(
        "cross zero" in caveat.lower() and "cost saving" in caveat.lower()
        for caveat in uk["caveats"]
    )


def test_g36_human_review_proxy_does_not_invent_correction_rate() -> None:
    payload = load_human_review_proxy()
    assert payload["proxy_status"] == "temporary_proxy_in_use_until_human_review"
    assert payload["real_data_status"] == "pending"
    assert payload["source"]["human_correction_rate"] is None
    assert payload["source"]["correction_flags_available"] is False
    metrics = compute_human_review_metrics()
    assert metrics["reported"]["public_images"] == 24119
    assert metrics["reported"]["public_polygons"] == 39325
    assert metrics["reported"]["classes"] == 273
    assert metrics["reported"]["human_annotators_per_image"] == 1
    assert metrics["derived"] == {
        "polygons_per_image": 1.63,
        "private_test_annotations_per_image": 1.57,
        "top_map_round4": 0.568,
        "top_mar_round3": 0.885,
        "human_correction_rate": None,
        "correction_flags_available": False,
    }


def test_g36_g12_helpsteer2_metrics_keep_spearman_null() -> None:
    payload = load_g12_proxy()
    assert payload["proxy_status"] == (
        "temporary_proxy_in_use_until_human_ratings"
    )
    assert payload["real_data_status"] == "pending"
    assert payload["source"]["g12_spearman_with_real_answers"] is None
    metrics = compute_g12_metrics()
    assert metrics["counts"] == {
        "prompts": 10681,
        "samples": 21362,
        "responses_per_prompt": 2,
        "annotators_min": 3,
        "annotators_max": 5,
        "mean_annotators_per_sample": 3.41,
        "annotators_approx": 1000,
        "attribute_count": 5,
        "scale_min": 0,
        "scale_max": 4,
    }
    assert metrics["attributes"] == [
        "helpfulness",
        "correctness",
        "coherence",
        "complexity",
        "verbosity",
    ]
    assert metrics["kappa_final"] == {
        "helpfulness": 0.791,
        "correctness": 0.793,
        "coherence": 0.428,
        "complexity": 0.427,
        "verbosity": 0.548,
    }
    assert metrics["derived"] == {
        "estimated_total_response_judgments_approx": 72844,
        "kappa_initial_mean": 0.348,
        "kappa_after_improvements_mean": 0.552,
        "kappa_post_processing_mean": 0.597,
        "kappa_post_processing_min": 0.427,
        "kappa_post_processing_max": 0.793,
        "g12_spearman_with_real_answers": None,
        "g12_calibration_status_preserved": "awaiting_human_ratings",
    }


def test_g36_household_proxy_keeps_share_and_feedback_metrics_null() -> None:
    payload = load_household_proxy()
    assert payload["proxy_status"] == (
        "temporary_proxy_in_use_until_real_household_data"
    )
    assert payload["real_data_status"] == "pending"
    assert payload["source"]["share_usage_events_for_shiheng"] is None
    assert payload["source"]["household_feedback_events_for_shiheng"] is None
    metrics = compute_household_metrics()
    assert metrics["reported"]["platform"] == "foodsharing.de"
    assert metrics["reported"]["as_of"] == "2025-08"
    assert metrics["reported"]["members_reported"] == 185000
    assert metrics["reported"]["districts_approx"] == 1000
    assert metrics["reported"]["cumulative_food_saved_kg_min"] == 254000000
    assert metrics["reported"]["completed_pickups_min"] == 14000000
    assert metrics["reported"]["average_rescue_missions_per_day"] == 8800
    assert metrics["derived"] == {
        "kg_saved_per_completed_pickup_approx": 18.14,
        "annualized_pickups_at_daily_average_approx": 3212000,
        "completed_pickups_per_member_approx": 75.68,
        "share_usage_events_for_shiheng": None,
        "household_feedback_events_for_shiheng": None,
    }


def test_g36_run_writes_deterministic_report_and_preserves_upstream(
    tmp_path: Path,
) -> None:
    upstream_before = {
        name: _sha256(path) for name, path in UPSTREAM_REPORT_PATHS.items()
    }
    generated_at = "2026-12-18T00:00:00+00:00"
    summary = run_g36_evaluation(out_dir=tmp_path, generated_at=generated_at)
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert summary["generated_at"] == generated_at
    assert summary["temporary_proxy_policy"]["real_data_replacement_required"] is True
    assert set(summary["gaps"]) == set(REQUIRED_GAP_IDS)
    assert all(
        gap["real_data_status"] == "pending"
        and gap["status"].startswith("temporary_proxy_in_use_until_")
        for gap in summary["gaps"].values()
    )
    assert summary["gaps"]["enterprise_canteen_history_cost_field_reduction"][
        "evidence"
    ]["google_corporate_dining_2025"]["derived"][
        "waste_prevented_kg_total_approx"
    ] == 155.17
    assert summary["gaps"]["human_review_g26_g28"]["evidence"][
        "human_correction_rate"
    ] is None
    assert summary["gaps"]["g12_human_ratings"]["evidence"]["derived"][
        "g12_spearman_with_real_answers"
    ] is None
    assert summary["gaps"]["real_household_feedback_share"]["evidence"][
        "derived"
    ]["share_usage_events_for_shiheng"] is None
    assert summary["upstream_reports"] == {
        name: {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "sha256": upstream_before[name],
            "bytes": path.stat().st_size,
        }
        for name, path in UPSTREAM_REPORT_PATHS.items()
    }
    assert {
        name: _sha256(path) for name, path in UPSTREAM_REPORT_PATHS.items()
    } == upstream_before

    summary_path = tmp_path / "summary.json"
    manifest = _read_json(tmp_path / "manifest.json")
    assert manifest["eval_version"] == EVAL_VERSION
    assert set(manifest["inputs"]) == {
        DEFAULT_SOURCES_PATH.name,
        DEFAULT_CANTEEN_PATH.name,
        DEFAULT_G12_PATH.name,
        DEFAULT_HUMAN_REVIEW_PATH.name,
        DEFAULT_HOUSEHOLD_PATH.name,
    }
    assert manifest["inputs"][DEFAULT_SOURCES_PATH.name] == {
        "sha256": _sha256(DEFAULT_SOURCES_PATH),
        "bytes": DEFAULT_SOURCES_PATH.stat().st_size,
    }
    assert manifest["files"]["summary.json"] == {
        "sha256": _sha256(summary_path),
        "bytes": summary_path.stat().st_size,
    }

    second_dir = tmp_path / "second"
    second_dir.mkdir()
    run_g36_evaluation(out_dir=second_dir, generated_at=generated_at)
    assert (second_dir / "summary.json").read_bytes() == summary_path.read_bytes()
    assert (second_dir / "manifest.json").read_bytes() == (
        tmp_path / "manifest.json"
    ).read_bytes()


@pytest.mark.parametrize(
    ("loader", "path", "mutate", "message"),
    [
        (
            load_followup_sources,
            DEFAULT_SOURCES_PATH,
            lambda data: data["gaps"][0].__setitem__("real_data_status", "complete"),
            "real_data_status",
        ),
        (
            load_canteen_proxy,
            DEFAULT_CANTEEN_PATH,
            lambda data: data.__setitem__("proxy_status", "final"),
            "proxy_status",
        ),
        (
            load_g12_proxy,
            DEFAULT_G12_PATH,
            lambda data: data["source"].__setitem__(
                "g12_spearman_with_real_answers", 0.8
            ),
            "g12_spearman",
        ),
        (
            load_human_review_proxy,
            DEFAULT_HUMAN_REVIEW_PATH,
            lambda data: data["source"].__setitem__("human_correction_rate", 0.1),
            "human_correction_rate",
        ),
        (
            load_household_proxy,
            DEFAULT_HOUSEHOLD_PATH,
            lambda data: data["source"].__setitem__(
                "share_usage_events_for_shiheng", 0
            ),
            "share_usage_events",
        ),
    ],
)
def test_g36_rejects_proxy_claims_or_status_tampering(
    tmp_path: Path,
    loader: Any,
    path: Path,
    mutate: Any,
    message: str,
) -> None:
    payload = copy.deepcopy(_read_json(path))
    mutate(payload)
    tampered = tmp_path / path.name
    tampered.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        loader(tampered)