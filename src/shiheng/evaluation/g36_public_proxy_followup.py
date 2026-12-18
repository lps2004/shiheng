"""G36 follow-up public-proxy pack for the four remaining P1 real-data gaps.

G31 established temporary public proxies and G33 expanded them. G36 adds a
further round of stronger published public aggregates without claiming any of
them are real Shiheng enterprise/human/household results:

- Enterprise canteen history/cost & field reduction: Google corporate-dining
  plate-waste RCT aggregate (Scientific Reports 2025: 13,150 scanned user
  meals, 6 workplace cafes, 5 countries, 11.8 g waste prevented/person vs
  38.2 g baseline, ~31% relative prevention) and a UK worksite-cafeteria
  stepped-wedge RCT aggregate (IJBNPA 2026: 6 sites, 26,170 meal sales,
  42 site-weeks; revenue and food-waste CIs cross zero, no demonstrated cost
  saving). Neither source exposes a raw enterprise ledger.
- Human review for G26/G28: MyFoodRepo-273 benchmark aggregate (Frontiers in
  Nutrition 2022, CC BY 4.0 open set: 24,119 images, 39,325 polygons, 273
  classes, one trained human annotator per image correcting algorithm
  submissions; private test 5,000 images/7,865 annotations). No per-image human
  correction rate is reported.
- G12 human ratings: NVIDIA HelpSteer2 aggregate (CC BY 4.0: 21,362 samples
  from 10,681 prompts, 3-5 annotators with mean 3.41, five 0-4 Likert
  attributes, quadratic weighted Cohen's kappa post-processing 0.791/0.793/
  0.428/0.427/0.548). This is not human rating of Shiheng's 50 RAG answers and
  yields no paired judge Spearman.
- Household feedback/sharing: Foodsharing.de CHI 2026 paper aggregate (as of
  2025-08: 185,000 members reported, nearly 1,000 districts, >254 million kg
  food saved, >14 million completed pick-ups, average 8,800 rescue missions/
  day, 25 interviews). It is not Shiheng family share-link usage or feedback.

All four gaps keep ``real_data_status="pending"`` and temporary proxy statuses;
this module never rewrites G12/G26/G28/G31/G33 reports and never invents human
correction rates, G12 Spearman values, enterprise baselines/cost savings, or
household share events.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

EVAL_VERSION = "p1-public-proxy-followup-v1"
REPORT_SCHEMA_VERSION = "g36-public-proxy-followup-v1"
SOURCES_SCHEMA_VERSION = "g36-public-proxy-sources-v1"
CANTEEN_SCHEMA_VERSION = "g36-canteen-field-proxy-v1"
G12_SCHEMA_VERSION = "g36-g12-human-rating-proxy-v1"
HUMAN_REVIEW_SCHEMA_VERSION = "g36-human-review-proxy-v1"
HOUSEHOLD_SCHEMA_VERSION = "g36-household-sharing-proxy-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCES_PATH = REPO_ROOT / "data" / "reference" / "g36_public_proxy_sources.json"
DEFAULT_CANTEEN_PATH = REPO_ROOT / "data" / "reference" / "g36_canteen_field_proxy.json"
DEFAULT_G12_PATH = REPO_ROOT / "data" / "reference" / "g36_g12_human_rating_proxy.json"
DEFAULT_HUMAN_REVIEW_PATH = (
    REPO_ROOT / "data" / "reference" / "g36_human_review_proxy.json"
)
DEFAULT_HOUSEHOLD_PATH = (
    REPO_ROOT / "data" / "reference" / "g36_household_sharing_proxy.json"
)
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g36"
REQUIRED_GAP_IDS = (
    "enterprise_canteen_history_cost_field_reduction",
    "human_review_g26_g28",
    "g12_human_ratings",
    "real_household_feedback_share",
)
EXPECTED_DATASET_IDS = (
    "foodsharing_de_platform_2025",
    "google_corporate_dining_social_norms_2025",
    "helpsteer2_human_ratings_2024",
    "myfoodrepo_273_human_corrections_2022",
    "uk_worksite_cafeteria_vegetarian_rct_2026",
)
UPSTREAM_REPORT_PATHS = {
    "g12_judge_calibration": REPO_ROOT / "eval" / "reports" / "g12" / "judge_calibration.json",
    "g26_summary": REPO_ROOT / "eval" / "reports" / "g26" / "summary.json",
    "g28_summary": REPO_ROOT / "eval" / "reports" / "g28" / "summary.json",
    "g31_summary": REPO_ROOT / "eval" / "reports" / "g31" / "summary.json",
    "g33_summary": REPO_ROOT / "eval" / "reports" / "g33" / "summary.json",
}
HELPSTEER2_ATTRIBUTES = (
    "helpfulness",
    "correctness",
    "coherence",
    "complexity",
    "verbosity",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_fingerprint(path: Path) -> dict[str, Any]:
    return {"sha256": _sha256(path), "bytes": path.stat().st_size}


def _read_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path.name} must be a JSON object")
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _require_list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    return value


def _require_str(mapping: Mapping[str, Any], key: str, name: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}.{key} must be a non-empty string")
    return value


def _require_int(mapping: Mapping[str, Any], key: str, name: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name}.{key} must be an integer")
    return value


def _require_number(mapping: Mapping[str, Any], key: str, name: str) -> float:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}.{key} must be numeric")
    return float(value)


def _require_bool(mapping: Mapping[str, Any], key: str, name: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"{name}.{key} must be a boolean")
    return value


def _require_str_list(value: Any, name: str) -> list[str]:
    entries = _require_list(value, name)
    items: list[str] = []
    for entry in entries:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(f"{name}[] must be non-empty strings")
        items.append(entry)
    return items


def load_followup_sources(path: Path | None = None) -> dict[str, Any]:
    source_path = path if path is not None else DEFAULT_SOURCES_PATH
    payload = _read_json_object(source_path)
    if payload.get("schema_version") != SOURCES_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    used_ids = _require_str_list(payload.get("used_dataset_ids"), "used_dataset_ids")
    if used_ids != list(EXPECTED_DATASET_IDS):
        raise ValueError(f"unexpected used_dataset_ids: {used_ids!r}")
    count = _require_int(payload, "proxy_datasets_count", "sources")
    if count != len(used_ids):
        raise ValueError("proxy_datasets_count must match used_dataset_ids")
    considered_raw = _require_list(payload.get("considered_not_used"), "considered_not_used")
    considered: list[dict[str, str]] = []
    considered_ids: list[str] = []
    for entry in considered_raw:
        item = _require_mapping(entry, "considered_not_used[]")
        item_id = _require_str(item, "id", "considered_not_used[]")
        reason = _require_str(item, "reason", f"considered_not_used[{item_id}]")
        if item_id in considered_ids:
            raise ValueError(f"duplicate considered_not_used id {item_id!r}")
        if item_id in used_ids:
            raise ValueError(f"considered_not_used id {item_id!r} also used")
        considered_ids.append(item_id)
        considered.append({"id": item_id, "reason": reason})
    gaps_raw = _require_list(payload.get("gaps"), "gaps")
    gaps: dict[str, dict[str, Any]] = {}
    assigned_g36_ids: list[str] = []
    for entry in gaps_raw:
        item = _require_mapping(entry, "gaps[]")
        gap_id = _require_str(item, "id", "gaps[]")
        if gap_id in gaps:
            raise ValueError(f"duplicate gap id {gap_id!r}")
        proxy_status = _require_str(item, "proxy_status", f"gaps[{gap_id}]")
        if not proxy_status.startswith("temporary_proxy_in_use_until_"):
            raise ValueError(
                f"gap {gap_id!r} proxy_status must start with "
                "'temporary_proxy_in_use_until_'"
            )
        if item.get("real_data_status") != "pending":
            raise ValueError(f"gap {gap_id!r} real_data_status must stay 'pending'")
        g31_ids = _require_str_list(
            item.get("g31_existing_proxy_dataset_ids"),
            f"gaps[{gap_id}].g31_existing_proxy_dataset_ids",
        )
        g33_ids = _require_str_list(
            item.get("g33_added_proxy_dataset_ids"),
            f"gaps[{gap_id}].g33_added_proxy_dataset_ids",
        )
        g36_ids = _require_str_list(
            item.get("g36_added_proxy_dataset_ids"),
            f"gaps[{gap_id}].g36_added_proxy_dataset_ids",
        )
        if not g36_ids:
            raise ValueError(f"gap {gap_id!r} must list g36_added_proxy_dataset_ids")
        for dataset_id in g36_ids:
            if dataset_id not in used_ids:
                raise ValueError(
                    f"gap {gap_id!r} references unknown g36 dataset {dataset_id!r}"
                )
            if dataset_id in assigned_g36_ids:
                raise ValueError(f"g36 dataset {dataset_id!r} assigned to multiple gaps")
            assigned_g36_ids.append(dataset_id)
        gaps[gap_id] = {
            "proxy_status": proxy_status,
            "real_data_status": "pending",
            "g31_existing_proxy_dataset_ids": g31_ids,
            "g33_added_proxy_dataset_ids": g33_ids,
            "g36_added_proxy_dataset_ids": g36_ids,
            "note": _require_str(item, "note", f"gaps[{gap_id}]"),
        }
    if set(gaps) != set(REQUIRED_GAP_IDS):
        missing = sorted(set(REQUIRED_GAP_IDS) - set(gaps))
        extra = sorted(set(gaps) - set(REQUIRED_GAP_IDS))
        raise ValueError(f"gaps mismatch missing={missing} extra={extra}")
    if sorted(assigned_g36_ids) != sorted(used_ids):
        raise ValueError("g36 dataset assignments must cover used_dataset_ids exactly")
    return {
        "schema_version": SOURCES_SCHEMA_VERSION,
        "pack_version": _require_str(payload, "pack_version", "sources"),
        "scope_note": _require_str(payload, "scope_note", "sources"),
        "proxy_datasets_count": count,
        "used_dataset_ids": used_ids,
        "considered_not_used": considered,
        "considered_not_used_ids": considered_ids,
        "gaps": {gap_id: gaps[gap_id] for gap_id in REQUIRED_GAP_IDS},
    }


def _validate_common_source(
    payload: Mapping[str, Any], schema_version: str, status: str, name: str
) -> None:
    if payload.get("schema_version") != schema_version:
        raise ValueError(
            f"{name} unsupported schema_version {payload.get('schema_version')!r}"
        )
    if payload.get("proxy_status") != status:
        raise ValueError(f"{name} proxy_status must be {status!r}")
    if payload.get("real_data_status") != "pending":
        raise ValueError(f"{name} real_data_status must stay 'pending'")


def load_canteen_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_CANTEEN_PATH)
    _validate_common_source(
        payload,
        CANTEEN_SCHEMA_VERSION,
        "temporary_proxy_in_use_until_enterprise_data",
        "canteen",
    )
    sources = _require_mapping(payload.get("sources"), "canteen.sources")
    google = _require_mapping(
        sources.get("google_corporate_dining_2025"),
        "canteen.sources.google_corporate_dining_2025",
    )
    uk = _require_mapping(
        sources.get("uk_worksite_cafeteria_2026"),
        "canteen.sources.uk_worksite_cafeteria_2026",
    )
    google_rep = _require_mapping(google.get("reported"), "google.reported")
    for key in (
        "user_meals_scanned",
        "workplace_cafes",
        "countries",
    ):
        if _require_int(google_rep, key, "google.reported") <= 0:
            raise ValueError(f"google.reported.{key} must be positive")
    for key in (
        "average_waste_prevented_g_per_person",
        "baseline_waste_per_person_g",
        "reported_relative_prevention_percent",
    ):
        if _require_number(google_rep, key, "google.reported") <= 0:
            raise ValueError(f"google.reported.{key} must be positive")
    uk_rep = _require_mapping(uk.get("reported"), "uk.reported")
    for key in ("sites", "duration_weeks", "meal_sales", "site_weeks"):
        if _require_int(uk_rep, key, "uk.reported") <= 0:
            raise ValueError(f"uk.reported.{key} must be positive")
    if _require_number(
        uk_rep, "food_waste_ci_low_kg", "uk.reported"
    ) > _require_number(uk_rep, "food_waste_change_kg", "uk.reported") or (
        _require_number(uk_rep, "food_waste_change_kg", "uk.reported")
        > _require_number(uk_rep, "food_waste_ci_high_kg", "uk.reported")
    ):
        raise ValueError("uk.reported food_waste estimate must lie inside its CI")
    if _require_number(
        uk_rep, "revenue_ci_low_gbp", "uk.reported"
    ) > _require_number(uk_rep, "revenue_change_gbp", "uk.reported") or (
        _require_number(uk_rep, "revenue_change_gbp", "uk.reported")
        > _require_number(uk_rep, "revenue_ci_high_gbp", "uk.reported")
    ):
        raise ValueError("uk.reported revenue estimate must lie inside its CI")
    claims = _require_list(payload.get("claims_boundary"), "canteen.claims_boundary")
    if not claims or not all(isinstance(item, str) and item.strip() for item in claims):
        raise ValueError("canteen.claims_boundary must be non-empty strings")
    return payload


def _compute_canteen_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    sources = _require_mapping(payload["sources"], "canteen.sources")
    google = _require_mapping(
        sources["google_corporate_dining_2025"], "google source"
    )
    uk = _require_mapping(sources["uk_worksite_cafeteria_2026"], "uk source")
    google_rep = dict(_require_mapping(google["reported"], "google.reported"))
    uk_rep = dict(_require_mapping(uk["reported"], "uk.reported"))
    meals = _require_int(google_rep, "user_meals_scanned", "google.reported")
    prevented_g = _require_number(
        google_rep, "average_waste_prevented_g_per_person", "google.reported"
    )
    baseline_g = _require_number(
        google_rep, "baseline_waste_per_person_g", "google.reported"
    )
    reported_percent = _require_number(
        google_rep, "reported_relative_prevention_percent", "google.reported"
    )
    uk_meals = _require_int(uk_rep, "meal_sales", "uk.reported")
    uk_site_weeks = _require_int(uk_rep, "site_weeks", "uk.reported")
    revenue_low = _require_number(uk_rep, "revenue_ci_low_gbp", "uk.reported")
    revenue_high = _require_number(uk_rep, "revenue_ci_high_gbp", "uk.reported")
    waste_low = _require_number(uk_rep, "food_waste_ci_low_kg", "uk.reported")
    waste_high = _require_number(uk_rep, "food_waste_ci_high_kg", "uk.reported")
    waste_cost_low = _require_number(
        uk_rep, "food_waste_cost_ci_low_gbp", "uk.reported"
    )
    waste_cost_high = _require_number(
        uk_rep, "food_waste_cost_ci_high_gbp", "uk.reported"
    )
    return {
        "google_corporate_dining_2025": {
            "source_id": _require_str(google, "dataset_id", "google"),
            "title": _require_str(google, "title", "google"),
            "url": _require_str(google, "url", "google"),
            "doi": _require_str(google, "doi", "google"),
            "license": _require_str(google, "license", "google"),
            "study_kind": _require_str(google, "study_kind", "google"),
            "access_kind": _require_str(google, "access_kind", "google"),
            "reported": google_rep,
            "derived": {
                "waste_prevented_kg_total_approx": round(
                    meals * prevented_g / 1000.0, 2
                ),
                "baseline_waste_kg_total_approx": round(
                    meals * baseline_g / 1000.0, 2
                ),
                "ratio_based_prevention_percent": round(
                    prevented_g / baseline_g * 100.0, 2
                ),
                "reported_prevention_percent": round(reported_percent, 2),
            },
            "caveats": _require_str_list(google.get("caveats"), "google.caveats"),
        },
        "uk_worksite_cafeteria_2026": {
            "source_id": _require_str(uk, "dataset_id", "uk"),
            "title": _require_str(uk, "title", "uk"),
            "url": _require_str(uk, "url", "uk"),
            "doi": _require_str(uk, "doi", "uk"),
            "license": _require_str(uk, "license", "uk"),
            "study_kind": _require_str(uk, "study_kind", "uk"),
            "access_kind": _require_str(uk, "access_kind", "uk"),
            "reported": uk_rep,
            "derived": {
                "meals_per_site_week": round(uk_meals / uk_site_weeks, 2),
                "revenue_ci_crosses_zero": revenue_low <= 0 <= revenue_high,
                "food_waste_ci_crosses_zero": waste_low <= 0 <= waste_high,
                "food_waste_cost_ci_crosses_zero": waste_cost_low
                <= 0
                <= waste_cost_high,
            },
            "caveats": _require_str_list(uk.get("caveats"), "uk.caveats"),
        },
    }


def compute_canteen_metrics() -> dict[str, Any]:
    return _compute_canteen_from_payload(load_canteen_proxy())


def load_g12_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_G12_PATH)
    _validate_common_source(
        payload,
        G12_SCHEMA_VERSION,
        "temporary_proxy_in_use_until_human_ratings",
        "g12",
    )
    source = _require_mapping(payload.get("source"), "g12.source")
    if source.get("g12_spearman_with_real_answers") is not None:
        raise ValueError("g12.source.g12_spearman_with_real_answers must stay null")
    if source.get("g12_calibration_status_preserved") != "awaiting_human_ratings":
        raise ValueError(
            "g12.source.g12_calibration_status_preserved must stay "
            "'awaiting_human_ratings'"
        )
    rep = _require_mapping(source.get("reported"), "g12.reported")
    for key in (
        "prompts",
        "samples",
        "responses_per_prompt",
        "annotators_min",
        "annotators_max",
        "annotators_approx",
    ):
        if _require_int(rep, key, "g12.reported") <= 0:
            raise ValueError(f"g12.reported.{key} must be positive")
    mean_annotators = _require_number(
        rep, "mean_annotators_per_sample", "g12.reported"
    )
    if not (
        _require_int(rep, "annotators_min", "g12.reported")
        <= mean_annotators
        <= _require_int(rep, "annotators_max", "g12.reported")
    ):
        raise ValueError("g12 mean annotators must lie between min and max")
    if _require_int(rep, "samples", "g12.reported") != (
        _require_int(rep, "prompts", "g12.reported")
        * _require_int(rep, "responses_per_prompt", "g12.reported")
    ):
        raise ValueError("g12 samples must equal prompts * responses_per_prompt")
    if _require_int(rep, "scale_min", "g12.reported") != 0 or _require_int(
        rep, "scale_max", "g12.reported"
    ) != 4:
        raise ValueError("g12 HelpSteer2 scale must be 0-4")
    attributes = _require_str_list(rep.get("attributes"), "g12.reported.attributes")
    if attributes != list(HELPSTEER2_ATTRIBUTES):
        raise ValueError(f"unexpected HelpSteer2 attributes: {attributes!r}")
    kappa = _require_mapping(
        rep.get("kappa_quadratic_weighted_cohen"),
        "g12.reported.kappa_quadratic_weighted_cohen",
    )
    for stage in ("initial_collection", "after_improvements", "post_processing"):
        stage_values = _require_mapping(kappa.get(stage), f"g12.kappa.{stage}")
        if set(stage_values) != set(HELPSTEER2_ATTRIBUTES):
            raise ValueError(f"g12.kappa.{stage} attributes mismatch")
        for attribute in HELPSTEER2_ATTRIBUTES:
            value = _require_number(
                stage_values, attribute, f"g12.kappa.{stage}"
            )
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"g12.kappa.{stage}.{attribute} must be in [0,1]")
    _require_str_list(source.get("caveats"), "g12.source.caveats")
    return payload


def _compute_g12_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    source = _require_mapping(payload["source"], "g12.source")
    rep = _require_mapping(source["reported"], "g12.reported")
    kappa = _require_mapping(
        rep["kappa_quadratic_weighted_cohen"], "g12.kappa"
    )
    initial = dict(_require_mapping(kappa["initial_collection"], "kappa.initial"))
    improved = dict(
        _require_mapping(kappa["after_improvements"], "kappa.after_improvements")
    )
    final = dict(_require_mapping(kappa["post_processing"], "kappa.post_processing"))
    samples = _require_int(rep, "samples", "g12.reported")
    mean_annotators = _require_number(
        rep, "mean_annotators_per_sample", "g12.reported"
    )
    return {
        "source_id": _require_str(source, "dataset_id", "g12.source"),
        "title": _require_str(source, "title", "g12.source"),
        "url": _require_str(source, "url", "g12.source"),
        "paper_url": _require_str(source, "paper_url", "g12.source"),
        "license": _require_str(source, "license", "g12.source"),
        "access_kind": _require_str(source, "access_kind", "g12.source"),
        "counts": {
            "prompts": _require_int(rep, "prompts", "g12.reported"),
            "samples": samples,
            "responses_per_prompt": _require_int(
                rep, "responses_per_prompt", "g12.reported"
            ),
            "annotators_min": _require_int(
                rep, "annotators_min", "g12.reported"
            ),
            "annotators_max": _require_int(
                rep, "annotators_max", "g12.reported"
            ),
            "mean_annotators_per_sample": mean_annotators,
            "annotators_approx": _require_int(
                rep, "annotators_approx", "g12.reported"
            ),
            "attribute_count": len(HELPSTEER2_ATTRIBUTES),
            "scale_min": _require_int(rep, "scale_min", "g12.reported"),
            "scale_max": _require_int(rep, "scale_max", "g12.reported"),
        },
        "attributes": list(HELPSTEER2_ATTRIBUTES),
        "kappa_initial": initial,
        "kappa_after_improvements": improved,
        "kappa_final": final,
        "derived": {
            "estimated_total_response_judgments_approx": round(
                samples * mean_annotators
            ),
            "kappa_initial_mean": round(
                sum(float(v) for v in initial.values()) / len(initial), 3
            ),
            "kappa_after_improvements_mean": round(
                sum(float(v) for v in improved.values()) / len(improved), 3
            ),
            "kappa_post_processing_mean": round(
                sum(float(v) for v in final.values()) / len(final), 3
            ),
            "kappa_post_processing_min": min(float(v) for v in final.values()),
            "kappa_post_processing_max": max(float(v) for v in final.values()),
            "g12_spearman_with_real_answers": None,
            "g12_calibration_status_preserved": _require_str(
                source, "g12_calibration_status_preserved", "g12.source"
            ),
        },
        "caveats": _require_str_list(source.get("caveats"), "g12.source.caveats"),
    }


def compute_g12_metrics() -> dict[str, Any]:
    return _compute_g12_from_payload(load_g12_proxy())


def load_human_review_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_HUMAN_REVIEW_PATH)
    _validate_common_source(
        payload,
        HUMAN_REVIEW_SCHEMA_VERSION,
        "temporary_proxy_in_use_until_human_review",
        "human_review",
    )
    source = _require_mapping(payload.get("source"), "human_review.source")
    if source.get("human_correction_rate") is not None:
        raise ValueError(
            "human_review.source.human_correction_rate must stay null"
        )
    if _require_bool(
        source, "correction_flags_available", "human_review.source"
    ):
        raise ValueError(
            "human_review.source.correction_flags_available must stay false"
        )
    rep = _require_mapping(source.get("reported"), "human_review.reported")
    for key in (
        "public_images",
        "public_polygons",
        "classes",
        "min_annotations_per_class",
        "private_test_images_round4",
        "private_test_annotations_round4",
        "benchmark_participants",
        "benchmark_submissions",
        "human_annotators_per_image",
    ):
        if _require_int(rep, key, "human_review.reported") <= 0:
            raise ValueError(f"human_review.reported.{key} must be positive")
    if _require_int(
        rep, "human_annotators_per_image", "human_review.reported"
    ) != 1:
        raise ValueError("human_review reported annotators_per_image must be 1")
    for key in ("top_map_round4", "top_mar_round3"):
        value = _require_number(rep, key, "human_review.reported")
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"human_review.reported.{key} must be in [0,1]")
    _require_str_list(rep.get("annotation_process"), "human_review.annotation_process")
    _require_str_list(source.get("caveats"), "human_review.source.caveats")
    return payload


def _compute_human_review_from_payload(
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    source = _require_mapping(payload["source"], "human_review.source")
    rep = dict(_require_mapping(source["reported"], "human_review.reported"))
    images = _require_int(rep, "public_images", "human_review.reported")
    polygons = _require_int(rep, "public_polygons", "human_review.reported")
    test_images = _require_int(
        rep, "private_test_images_round4", "human_review.reported"
    )
    test_annotations = _require_int(
        rep, "private_test_annotations_round4", "human_review.reported"
    )
    return {
        "source_id": _require_str(source, "dataset_id", "human_review.source"),
        "title": _require_str(source, "title", "human_review.source"),
        "url": _require_str(source, "url", "human_review.source"),
        "aicrowd_url": _require_str(source, "aicrowd_url", "human_review.source"),
        "doi": _require_str(source, "doi", "human_review.source"),
        "license": _require_str(source, "license", "human_review.source"),
        "access_kind": _require_str(source, "access_kind", "human_review.source"),
        "reported": rep,
        "derived": {
            "polygons_per_image": round(polygons / images, 2),
            "private_test_annotations_per_image": round(
                test_annotations / test_images, 2
            ),
            "top_map_round4": float(
                _require_number(rep, "top_map_round4", "human_review.reported")
            ),
            "top_mar_round3": float(
                _require_number(rep, "top_mar_round3", "human_review.reported")
            ),
            "human_correction_rate": None,
            "correction_flags_available": False,
        },
        "human_correction_rate": None,
        "correction_flags_available": False,
        "caveats": _require_str_list(source.get("caveats"), "human_review.source.caveats"),
    }


def compute_human_review_metrics() -> dict[str, Any]:
    return _compute_human_review_from_payload(load_human_review_proxy())


def load_household_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_HOUSEHOLD_PATH)
    _validate_common_source(
        payload,
        HOUSEHOLD_SCHEMA_VERSION,
        "temporary_proxy_in_use_until_real_household_data",
        "household",
    )
    source = _require_mapping(payload.get("source"), "household.source")
    if source.get("share_usage_events_for_shiheng") is not None:
        raise ValueError(
            "household.source.share_usage_events_for_shiheng must stay null"
        )
    if source.get("household_feedback_events_for_shiheng") is not None:
        raise ValueError(
            "household.source.household_feedback_events_for_shiheng must stay null"
        )
    rep = _require_mapping(source.get("reported"), "household.reported")
    for key in (
        "members_reported",
        "districts_approx",
        "cumulative_food_saved_kg_min",
        "completed_pickups_min",
        "average_rescue_missions_per_day",
        "interviews",
    ):
        if _require_int(rep, key, "household.reported") <= 0:
            raise ValueError(f"household.reported.{key} must be positive")
    _require_str_list(rep.get("countries"), "household.reported.countries")
    _require_str_list(source.get("caveats"), "household.source.caveats")
    return payload


def _compute_household_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    source = _require_mapping(payload["source"], "household.source")
    rep = dict(_require_mapping(source["reported"], "household.reported"))
    saved_kg = _require_int(
        rep, "cumulative_food_saved_kg_min", "household.reported"
    )
    pickups = _require_int(rep, "completed_pickups_min", "household.reported")
    members = _require_int(rep, "members_reported", "household.reported")
    daily = _require_int(
        rep, "average_rescue_missions_per_day", "household.reported"
    )
    return {
        "source_id": _require_str(source, "dataset_id", "household.source"),
        "title": _require_str(source, "title", "household.source"),
        "url": _require_str(source, "url", "household.source"),
        "doi": _require_str(source, "doi", "household.source"),
        "venue": _require_str(source, "venue", "household.source"),
        "license": _require_str(source, "license", "household.source"),
        "access_kind": _require_str(source, "access_kind", "household.source"),
        "reported": rep,
        "derived": {
            "kg_saved_per_completed_pickup_approx": round(
                saved_kg / pickups, 2
            ),
            "annualized_pickups_at_daily_average_approx": round(daily * 365),
            "completed_pickups_per_member_approx": round(
                pickups / members, 2
            ),
            "share_usage_events_for_shiheng": None,
            "household_feedback_events_for_shiheng": None,
        },
        "caveats": _require_str_list(source.get("caveats"), "household.source.caveats"),
    }


def compute_household_metrics() -> dict[str, Any]:
    return _compute_household_from_payload(load_household_proxy())


def _upstream_report_fingerprints() -> dict[str, dict[str, Any]]:
    fingerprints: dict[str, dict[str, Any]] = {}
    for name, path in UPSTREAM_REPORT_PATHS.items():
        if not path.exists():
            raise ValueError(f"upstream report missing: {path}")
        fingerprints[name] = {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            **_file_fingerprint(path),
        }
    return fingerprints


def run_g36_evaluation(
    *,
    sources_path: Path | None = None,
    canteen_path: Path | None = None,
    g12_path: Path | None = None,
    human_review_path: Path | None = None,
    household_path: Path | None = None,
    out_dir: Path | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    sources_file = sources_path if sources_path is not None else DEFAULT_SOURCES_PATH
    canteen_file = canteen_path if canteen_path is not None else DEFAULT_CANTEEN_PATH
    g12_file = g12_path if g12_path is not None else DEFAULT_G12_PATH
    human_file = (
        human_review_path
        if human_review_path is not None
        else DEFAULT_HUMAN_REVIEW_PATH
    )
    household_file = (
        household_path if household_path is not None else DEFAULT_HOUSEHOLD_PATH
    )
    output_dir = out_dir if out_dir is not None else DEFAULT_OUT_DIR

    sources = load_followup_sources(sources_file)
    canteen_metrics = _compute_canteen_from_payload(load_canteen_proxy(canteen_file))
    g12_metrics = _compute_g12_from_payload(load_g12_proxy(g12_file))
    human_metrics = _compute_human_review_from_payload(
        load_human_review_proxy(human_file)
    )
    household_metrics = _compute_household_from_payload(
        load_household_proxy(household_file)
    )

    gap_reports: dict[str, dict[str, Any]] = {
        "enterprise_canteen_history_cost_field_reduction": {
            "status": sources["gaps"][
                "enterprise_canteen_history_cost_field_reduction"
            ]["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": "corporate_worksite_field_study_aggregates",
            "source_ids": ["google_corporate_dining_social_norms_2025", "uk_worksite_cafeteria_vegetarian_rct_2026"],
            "g31_existing_proxy_dataset_ids": list(
                sources["gaps"][
                    "enterprise_canteen_history_cost_field_reduction"
                ]["g31_existing_proxy_dataset_ids"]
            ),
            "g33_added_proxy_dataset_ids": list(
                sources["gaps"][
                    "enterprise_canteen_history_cost_field_reduction"
                ]["g33_added_proxy_dataset_ids"]
            ),
            "g36_added_proxy_dataset_ids": list(
                sources["gaps"][
                    "enterprise_canteen_history_cost_field_reduction"
                ]["g36_added_proxy_dataset_ids"]
            ),
            "evidence": canteen_metrics,
            "reference_file": "data/reference/g36_canteen_field_proxy.json",
            "note": sources["gaps"][
                "enterprise_canteen_history_cost_field_reduction"
            ]["note"],
        },
        "human_review_g26_g28": {
            "status": sources["gaps"]["human_review_g26_g28"]["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": "human_annotated_food_recognition_benchmark_aggregate",
            "source_ids": ["myfoodrepo_273_human_corrections_2022"],
            "g31_existing_proxy_dataset_ids": list(
                sources["gaps"]["human_review_g26_g28"][
                    "g31_existing_proxy_dataset_ids"
                ]
            ),
            "g33_added_proxy_dataset_ids": list(
                sources["gaps"]["human_review_g26_g28"][
                    "g33_added_proxy_dataset_ids"
                ]
            ),
            "g36_added_proxy_dataset_ids": list(
                sources["gaps"]["human_review_g26_g28"][
                    "g36_added_proxy_dataset_ids"
                ]
            ),
            "evidence": {
                **human_metrics,
                "human_correction_rate": None,
                "correction_flags_available": False,
            },
            "reference_file": "data/reference/g36_human_review_proxy.json",
            "note": sources["gaps"]["human_review_g26_g28"]["note"],
        },
        "g12_human_ratings": {
            "status": sources["gaps"]["g12_human_ratings"]["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": "multi_annotator_five_attribute_llm_rating_aggregate",
            "source_ids": ["helpsteer2_human_ratings_2024"],
            "g31_existing_proxy_dataset_ids": list(
                sources["gaps"]["g12_human_ratings"][
                    "g31_existing_proxy_dataset_ids"
                ]
            ),
            "g33_added_proxy_dataset_ids": list(
                sources["gaps"]["g12_human_ratings"][
                    "g33_added_proxy_dataset_ids"
                ]
            ),
            "g36_added_proxy_dataset_ids": list(
                sources["gaps"]["g12_human_ratings"][
                    "g36_added_proxy_dataset_ids"
                ]
            ),
            "evidence": g12_metrics,
            "reference_file": "data/reference/g36_g12_human_rating_proxy.json",
            "note": sources["gaps"]["g12_human_ratings"]["note"],
        },
        "real_household_feedback_share": {
            "status": sources["gaps"]["real_household_feedback_share"][
                "proxy_status"
            ],
            "real_data_status": "pending",
            "proxy_type": "peer_to_peer_food_sharing_platform_aggregate",
            "source_ids": ["foodsharing_de_platform_2025"],
            "g31_existing_proxy_dataset_ids": list(
                sources["gaps"]["real_household_feedback_share"][
                    "g31_existing_proxy_dataset_ids"
                ]
            ),
            "g33_added_proxy_dataset_ids": list(
                sources["gaps"]["real_household_feedback_share"][
                    "g33_added_proxy_dataset_ids"
                ]
            ),
            "g36_added_proxy_dataset_ids": list(
                sources["gaps"]["real_household_feedback_share"][
                    "g36_added_proxy_dataset_ids"
                ]
            ),
            "evidence": household_metrics,
            "reference_file": "data/reference/g36_household_sharing_proxy.json",
            "note": sources["gaps"]["real_household_feedback_share"]["note"],
        },
    }
    generated = generated_at if generated_at is not None else datetime.now(UTC).isoformat()
    upstream = _upstream_report_fingerprints()
    summary: dict[str, Any] = {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": generated,
        "temporary_proxy_policy": {
            "mode": "followup_public_proxies_first_then_real_enterprise_or_human_replacement",
            "real_data_replacement_required": True,
            "claims_boundary": (
                "G36 仅新增公开临时代理数据, 四类真实数据缺口仍保持 real_data_status="
                "pending; 不改写 G12/G26/G28/G31/G33 原报告, 不把公开代理写成真实验收结果, "
                "不虚构人工修正率/G12 Spearman/企业台账/家庭分享事件。"
            ),
        },
        "public_proxy_sources": sources,
        "gaps": gap_reports,
        "upstream_reports": upstream,
        "notes": [
            "Independent G36 follow-up public-proxy pack; G12/G26/G28/G31/G33 reports remain unchanged.",
            "All four gaps still require real enterprise, human reviewer/rater, or household data.",
            "All values are published aggregates only; raw HelpSteer2 annotations, Google scans, UK trial records, and MyFoodRepo per-image correction flags were not downloaded; no cost-reduction, correction-rate, Spearman, or share-event metric is invented.",
        ],
    }
    summary_path = output_dir / "summary.json"
    _write_json(summary_path, summary)
    manifest: dict[str, Any] = {
        "generated_at": generated,
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": "python -m shiheng.evaluation.g36_public_proxy_followup run",
        "inputs": {
            sources_file.name: _file_fingerprint(sources_file),
            canteen_file.name: _file_fingerprint(canteen_file),
            g12_file.name: _file_fingerprint(g12_file),
            human_file.name: _file_fingerprint(human_file),
            household_file.name: _file_fingerprint(household_file),
        },
        "files": {
            "summary.json": _file_fingerprint(summary_path),
        },
        "upstream_reports": upstream,
        "notes": [
            "G36 adds a follow-up public temporary proxy pack without changing G12/G26/G28/G31/G33 reports.",
            "Published aggregates only; raw HelpSteer2 annotations, Google scans, UK trial records, and MyFoodRepo correction flags were not downloaded.",
            "All real-data statuses remain pending; no cost savings, human correction rate, G12 Spearman, or household share event is invented.",
        ],
    }
    _write_json(output_dir / "manifest.json", manifest)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="build G36 follow-up proxy report")
    run_parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES_PATH)
    run_parser.add_argument("--canteen", type=Path, default=DEFAULT_CANTEEN_PATH)
    run_parser.add_argument("--g12", type=Path, default=DEFAULT_G12_PATH)
    run_parser.add_argument(
        "--human-review", type=Path, default=DEFAULT_HUMAN_REVIEW_PATH
    )
    run_parser.add_argument("--household", type=Path, default=DEFAULT_HOUSEHOLD_PATH)
    run_parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] != "run":
        raw_args = ["run", *raw_args]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    summary = run_g36_evaluation(
        sources_path=args.sources,
        canteen_path=args.canteen,
        g12_path=args.g12,
        human_review_path=args.human_review,
        household_path=args.household,
        out_dir=args.out_dir,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "eval_version": summary["eval_version"],
                "real_data_status": {
                    gap_id: gap["real_data_status"]
                    for gap_id, gap in summary["gaps"].items()
                },
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())