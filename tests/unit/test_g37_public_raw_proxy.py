"""G37 unit proof for the public raw/microdata proxy follow-up pack."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from shiheng.evaluation.g37_public_raw_proxy import (
    DEFAULT_G12_PATH,
    DEFAULT_HUMAN_REVIEW_PATH,
    DEFAULT_SOURCES_PATH,
    EVAL_VERSION,
    REPORT_SCHEMA_VERSION,
    REQUIRED_GAP_IDS,
    UPSTREAM_REPORT_PATHS,
    compute_g12_metrics,
    compute_human_review_metrics,
    load_g12_proxy,
    load_human_review_proxy,
    load_raw_proxy_sources,
    run_g37_evaluation,
)


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_g37_sources_registry_keeps_all_four_gaps_pending() -> None:
    sources = load_raw_proxy_sources()
    assert sources["proxy_datasets_count"] == 3
    assert sources["used_dataset_ids"] == [
        "crowdrag25_human_rag_judgments_2025",
        "dfood_tj_human_verified_chinese_meals_2026",
        "foodbd_double_annotated_meals_2025",
    ]
    assert sources["considered_not_used_ids"] == [
        "cn_food_waste_survey_2025",
        "foodaps_household_food_acquisition",
        "mealrec_user_meal_interactions",
        "pust_cafeteria_food_image_2026",
    ]
    assert set(sources["gaps"]) == set(REQUIRED_GAP_IDS)
    assert all(
        gap["proxy_status"].startswith("temporary_proxy_in_use_until_")
        and gap["real_data_status"] == "pending"
        for gap in sources["gaps"].values()
    )
    assert sources["gaps"]["enterprise_canteen_history_cost_field_reduction"][
        "g37_added_proxy_dataset_ids"
    ] == []
    assert sources["gaps"]["enterprise_canteen_history_cost_field_reduction"][
        "search_outcome"
    ] == "no_new_public_primary_enterprise_ledger_found"
    assert sources["gaps"]["human_review_g26_g28"][
        "g37_added_proxy_dataset_ids"
    ] == [
        "dfood_tj_human_verified_chinese_meals_2026",
        "foodbd_double_annotated_meals_2025",
    ]
    assert sources["gaps"]["g12_human_ratings"][
        "g37_added_proxy_dataset_ids"
    ] == ["crowdrag25_human_rag_judgments_2025"]
    assert sources["gaps"]["real_household_feedback_share"][
        "g37_added_proxy_dataset_ids"
    ] == []
    assert sources["gaps"]["real_household_feedback_share"][
        "search_outcome"
    ] == "no_new_public_household_share_or_feedback_event_log_found"


def test_g37_g12_raw_crowdrag_metrics_from_downloaded_file_aggregation() -> None:
    payload = load_g12_proxy()
    assert payload["proxy_status"] == (
        "temporary_proxy_in_use_until_human_ratings"
    )
    assert payload["real_data_status"] == "pending"
    assert payload["source"]["g12_spearman_with_real_answers"] is None
    metrics = compute_g12_metrics()
    assert metrics["raw_file"] == {
        "filename": "ratings.jsonl.gz",
        "bytes": 726948,
        "sha256": "37c13dad214b05cffbe5c4d8ea99ab86ec0b5d3161c121056f7c8e4dacbda3f1",
    }
    assert metrics["counts"] == {
        "questionnaires": 1352,
        "topics": 65,
        "unique_response_pairs": 975,
        "reverse_pair_extra_rows": 377,
        "workers_unique": 420,
        "worker_slots": 6760,
        "workers_per_questionnaire": 5,
        "judgments_per_dimension": 6760,
        "total_judgments": 47320,
        "dimensions": 7,
    }
    assert metrics["per_dimension"]["quality_overall"]["votes"] == {
        "a": 3268,
        "n": 0,
        "b": 3492,
    }
    assert metrics["per_dimension"]["quality_overall"][
        "krippendorff_alpha_nominal"
    ] == 0.1692
    assert metrics["per_dimension"]["coverage_broad"][
        "krippendorff_alpha_nominal"
    ] == 0.1912
    assert metrics["derived"] == {
        "mean_pairwise_rater_agreement_pct": 45.09,
        "mean_krippendorff_alpha_nominal": 0.1409,
        "min_krippendorff_alpha_nominal": 0.0724,
        "max_krippendorff_alpha_nominal": 0.1912,
        "quality_overall_krippendorff_alpha_nominal": 0.1692,
        "raw_judgments_accounted_for": 47320,
        "g12_spearman_with_real_answers": None,
        "g12_calibration_status_preserved": "awaiting_human_ratings",
    }


def test_g37_human_review_metadata_keeps_correction_rate_null() -> None:
    payload = load_human_review_proxy()
    assert payload["proxy_status"] == (
        "temporary_proxy_in_use_until_human_review"
    )
    assert payload["real_data_status"] == "pending"
    assert payload["human_correction_rate"] is None
    assert payload["correction_flags_available"] is False
    assert payload["is_per_image_audit_of_g26_g28_outputs"] is False
    metrics = compute_human_review_metrics()
    assert metrics["dfood_tj"]["reported"] == {
        "hospital_meal_images": 3280,
        "hospitalized_diabetic_patients": 91,
        "food_types_in_nutrition_set": 101,
        "manual_segmentation_images": 3932,
        "food_weight_actually_measured": True,
        "hospital_nutrition_department_verified": True,
        "manual_polygon_annotations": True,
    }
    assert metrics["dfood_tj"]["derived"] == {
        "images_per_patient_approx": 36.04,
        "dataset_size_gb_decimal": 26.2,
        "dataset_size_gib": 24.4,
        "human_correction_rate": None,
        "correction_flags_available": False,
    }
    assert metrics["foodbd"]["reported"] == {
        "meal_images": 3523,
        "food_classes": 67,
        "polygon_annotations": 12575,
        "expert_nutrition_reviewed_images": 1837,
        "second_annotator_cross_check_percent_approx": 30.0,
        "discrepancies_resolved_by_discussion_and_expert_input": True,
    }
    assert metrics["foodbd"]["derived"] == {
        "polygon_annotations_per_image": 3.57,
        "cross_checked_images_approx": 1057,
        "expert_nutrition_reviewed_percent": 52.14,
        "repository_files": 7054,
        "repository_bytes": 365112103,
        "human_correction_rate": None,
        "correction_flags_available": False,
    }
    assert metrics["combined"] == {
        "human_correction_rate": None,
        "correction_flags_available": False,
        "is_per_image_audit_of_g26_g28_outputs": False,
    }


def test_g37_run_writes_deterministic_report_and_preserves_upstream(
    tmp_path: Path,
) -> None:
    upstream_before = {
        name: _sha256(path) for name, path in UPSTREAM_REPORT_PATHS.items()
    }
    generated_at = "2026-12-18T00:00:00+00:00"
    summary = run_g37_evaluation(out_dir=tmp_path, generated_at=generated_at)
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
    enterprise = summary["gaps"][
        "enterprise_canteen_history_cost_field_reduction"
    ]
    assert enterprise["evidence"] == {
        "new_g37_public_enterprise_ledger_found": False,
        "enterprise_canteen_history_or_cost_for_shiheng": None,
        "field_cost_reduction_for_shiheng": None,
    }
    household = summary["gaps"]["real_household_feedback_share"]
    assert household["evidence"] == {
        "new_g37_public_household_share_event_log_found": False,
        "share_usage_events_for_shiheng": None,
        "household_feedback_events_for_shiheng": None,
    }
    assert summary["gaps"]["g12_human_ratings"]["evidence"]["derived"][
        "g12_spearman_with_real_answers"
    ] is None
    assert summary["gaps"]["human_review_g26_g28"]["evidence"]["combined"] == {
        "human_correction_rate": None,
        "correction_flags_available": False,
        "is_per_image_audit_of_g26_g28_outputs": False,
    }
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
        DEFAULT_G12_PATH.name,
        DEFAULT_HUMAN_REVIEW_PATH.name,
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
    run_g37_evaluation(out_dir=second_dir, generated_at=generated_at)
    assert (second_dir / "summary.json").read_bytes() == summary_path.read_bytes()
    assert (second_dir / "manifest.json").read_bytes() == (
        tmp_path / "manifest.json"
    ).read_bytes()


@pytest.mark.parametrize(
    ("loader", "path", "mutate", "message"),
    [
        (
            load_raw_proxy_sources,
            DEFAULT_SOURCES_PATH,
            lambda data: data["gaps"][0].__setitem__("real_data_status", "complete"),
            "real_data_status",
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
            load_g12_proxy,
            DEFAULT_G12_PATH,
            lambda data: data["source"]["raw_derived"].__setitem__(
                "total_judgments", 1
            ),
            "total_judgments",
        ),
        (
            load_human_review_proxy,
            DEFAULT_HUMAN_REVIEW_PATH,
            lambda data: data.__setitem__("human_correction_rate", 0.1),
            "human_correction_rate",
        ),
        (
            load_human_review_proxy,
            DEFAULT_HUMAN_REVIEW_PATH,
            lambda data: data.__setitem__("correction_flags_available", True),
            "correction_flags_available",
        ),
        (
            load_human_review_proxy,
            DEFAULT_HUMAN_REVIEW_PATH,
            lambda data: data["sources"][
                "dfood_tj_human_verified_chinese_meals_2026"
            ].__setitem__("conditions_of_access", "RESTRICTED"),
            "conditions_of_access",
        ),
        (
            load_human_review_proxy,
            DEFAULT_HUMAN_REVIEW_PATH,
            lambda data: data.__setitem__("proxy_status", "final"),
            "proxy_status",
        ),
    ],
)
def test_g37_rejects_proxy_claims_or_status_tampering(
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