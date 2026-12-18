"""G37 public raw/microdata public-proxy follow-up for pending P1 gaps.

G36 added five published public aggregates. G37 goes one level deeper where
public primary evidence exists without inventing Shiheng-specific results:

- G12 human ratings: CrowdRAG-25 raw individual human judgments were downloaded
  from the official Webis repository (1,352 pair questionnaires, 65 topics,
  975 unique response pairs, 420 workers, 6,760 worker slots, 47,320 pairwise
  human judgments across seven RAG utility dimensions). Local aggregation
  computes vote distributions, unanimity, rater agreement and Krippendorff's
  nominal alpha. This is RAG-specific raw human evidence, but pairwise rather
  than pointwise 1-5 ratings and not ratings of Shiheng's 50 RAG answers, so
  G12 Spearman remains null.
- G26/G28 human review: DFood-TJ datasheet metadata records 3,280 Chinese
  hospital-meal photos from 91 hospitalized diabetic patients with actual
  measured food weights, hospital nutrition-department verification, and 3,932
  manually segmented images (CC0 1.0, PUBLIC, ~26.2 GB). FoodBD repository
  metadata records 3,523 meal photos, 3,523 annotation files, 12,575 polygon
  annotations, ~30% second-annotator cross-checking and 1,837 expert-reviewed
  nutrition records (CC BY 4.0). Neither is a per-image human audit of Shiheng
  G26/G28 outputs, and no human correction rate is reported.
- Enterprise canteen ledger/cost and household share/feedback events: G37 found
  no new public primary records; both gaps keep their prior proxies and stay
  pending with Shiheng-specific fields null.

All four gaps keep ``real_data_status="pending"``; this module never rewrites
G12/G26/G28/G31/G33/G36 reports and never invents correction rates, Spearman
values, enterprise savings, or household share events.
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

EVAL_VERSION = "p1-public-raw-proxy-followup-v1"
REPORT_SCHEMA_VERSION = "g37-public-raw-proxy-followup-v1"
SOURCES_SCHEMA_VERSION = "g37-public-raw-proxy-sources-v1"
G12_SCHEMA_VERSION = "g37-g12-crowdrag-proxy-v1"
HUMAN_REVIEW_SCHEMA_VERSION = "g37-human-verified-meal-proxy-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCES_PATH = REPO_ROOT / "data" / "reference" / "g37_public_raw_proxy_sources.json"
DEFAULT_G12_PATH = REPO_ROOT / "data" / "reference" / "g37_g12_crowdrag_proxy.json"
DEFAULT_HUMAN_REVIEW_PATH = (
    REPO_ROOT / "data" / "reference" / "g37_human_verified_meal_proxy.json"
)
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g37"
REQUIRED_GAP_IDS = (
    "enterprise_canteen_history_cost_field_reduction",
    "human_review_g26_g28",
    "g12_human_ratings",
    "real_household_feedback_share",
)
EXPECTED_DATASET_IDS = (
    "crowdrag25_human_rag_judgments_2025",
    "dfood_tj_human_verified_chinese_meals_2026",
    "foodbd_double_annotated_meals_2025",
)
EXPECTED_G12_DIMENSIONS = (
    "correctness_topical",
    "coherence_logical",
    "coherence_stylistic",
    "coverage_broad",
    "coverage_deep",
    "consistency_internal",
    "quality_overall",
)
EXPECTED_HUMAN_SOURCE_IDS = (
    "dfood_tj_human_verified_chinese_meals_2026",
    "foodbd_double_annotated_meals_2025",
)
UPSTREAM_REPORT_PATHS = {
    "g12_judge_calibration": REPO_ROOT / "eval" / "reports" / "g12" / "judge_calibration.json",
    "g26_summary": REPO_ROOT / "eval" / "reports" / "g26" / "summary.json",
    "g28_summary": REPO_ROOT / "eval" / "reports" / "g28" / "summary.json",
    "g31_summary": REPO_ROOT / "eval" / "reports" / "g31" / "summary.json",
    "g33_summary": REPO_ROOT / "eval" / "reports" / "g33" / "summary.json",
    "g36_summary": REPO_ROOT / "eval" / "reports" / "g36" / "summary.json",
    "g36_manifest": REPO_ROOT / "eval" / "reports" / "g36" / "manifest.json",
}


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


def load_raw_proxy_sources(path: Path | None = None) -> dict[str, Any]:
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
    assigned_ids: list[str] = []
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
        g37_ids = _require_str_list(
            item.get("g37_added_proxy_dataset_ids"),
            f"gaps[{gap_id}].g37_added_proxy_dataset_ids",
        )
        for dataset_id in g37_ids:
            if dataset_id not in used_ids:
                raise ValueError(
                    f"gap {gap_id!r} references unknown g37 dataset {dataset_id!r}"
                )
            if dataset_id in assigned_ids:
                raise ValueError(f"g37 dataset {dataset_id!r} assigned to multiple gaps")
            assigned_ids.append(dataset_id)
        gaps[gap_id] = {
            "proxy_status": proxy_status,
            "real_data_status": "pending",
            "g31_existing_proxy_dataset_ids": g31_ids,
            "g33_added_proxy_dataset_ids": g33_ids,
            "g36_added_proxy_dataset_ids": g36_ids,
            "g37_added_proxy_dataset_ids": g37_ids,
            "search_outcome": _require_str(item, "search_outcome", f"gaps[{gap_id}]"),
            "note": _require_str(item, "note", f"gaps[{gap_id}]"),
        }
    if set(gaps) != set(REQUIRED_GAP_IDS):
        missing = sorted(set(REQUIRED_GAP_IDS) - set(gaps))
        extra = sorted(set(gaps) - set(REQUIRED_GAP_IDS))
        raise ValueError(f"gaps mismatch missing={missing} extra={extra}")
    if sorted(assigned_ids) != sorted(used_ids):
        raise ValueError("g37 dataset assignments must cover used_dataset_ids exactly")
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


def load_g12_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_G12_PATH)
    _validate_common_source(
        payload,
        G12_SCHEMA_VERSION,
        "temporary_proxy_in_use_until_human_ratings",
        "g12",
    )
    source = _require_mapping(payload.get("source"), "g12.source")
    if source.get("dataset_id") != "crowdrag25_human_rag_judgments_2025":
        raise ValueError("g12.source.dataset_id must be crowdrag25_human_rag_judgments_2025")
    if source.get("g12_spearman_with_real_answers") is not None:
        raise ValueError("g12_spearman_with_real_answers must stay null")
    if source.get("g12_calibration_status_preserved") != "awaiting_human_ratings":
        raise ValueError("g12_calibration_status_preserved must stay awaiting_human_ratings")
    raw_file = _require_mapping(source.get("raw_file"), "g12.source.raw_file")
    sha = _require_str(raw_file, "sha256", "g12.source.raw_file")
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
        raise ValueError("g12.source.raw_file.sha256 must be lowercase hex")
    if _require_int(raw_file, "bytes", "g12.source.raw_file") <= 0:
        raise ValueError("g12.source.raw_file.bytes must be positive")
    derived = _require_mapping(source.get("raw_derived"), "g12.source.raw_derived")
    if list(_require_str_list(derived.get("dimensions"), "raw_derived.dimensions")) != list(
        EXPECTED_G12_DIMENSIONS
    ):
        raise ValueError("raw_derived.dimensions mismatch")
    if _require_int(derived, "questionnaires", "raw_derived") != 1352:
        raise ValueError("raw_derived.questionnaires must be 1352")
    if _require_int(derived, "topics", "raw_derived") != 65:
        raise ValueError("raw_derived.topics must be 65")
    if _require_int(derived, "unique_response_pairs", "raw_derived") != 975:
        raise ValueError("raw_derived.unique_response_pairs must be 975")
    if _require_int(derived, "workers_unique", "raw_derived") != 420:
        raise ValueError("raw_derived.workers_unique must be 420")
    if _require_int(derived, "worker_slots", "raw_derived") != 6760:
        raise ValueError("raw_derived.worker_slots must be 6760")
    if _require_int(derived, "judgments_per_dimension", "raw_derived") != 6760:
        raise ValueError("raw_derived.judgments_per_dimension must be 6760")
    if _require_int(derived, "total_judgments", "raw_derived") != 47320:
        raise ValueError("raw_derived.total_judgments must be 47320")
    per_dimension = _require_mapping(
        derived.get("per_dimension"), "raw_derived.per_dimension"
    )
    if set(per_dimension) != set(EXPECTED_G12_DIMENSIONS):
        raise ValueError("raw_derived.per_dimension keys mismatch")
    for dim in EXPECTED_G12_DIMENSIONS:
        detail = _require_mapping(per_dimension[dim], f"per_dimension[{dim}]")
        votes = _require_mapping(detail.get("votes"), f"per_dimension[{dim}].votes")
        gold = _require_mapping(detail.get("gold"), f"per_dimension[{dim}].gold")
        vote_total = sum(_require_int(votes, key, f"per_dimension[{dim}].votes") for key in ("a", "n", "b"))
        gold_total = sum(_require_int(gold, key, f"per_dimension[{dim}].gold") for key in ("a", "n", "b"))
        if vote_total != 6760:
            raise ValueError(f"{dim} votes must sum to 6760")
        if gold_total != 1352:
            raise ValueError(f"{dim} gold labels must sum to 1352")
        for key in (
            "unanimous_rows",
            "unanimous_pct",
            "mean_largest_vote_share_pct",
            "gold_vote_match_pct",
            "gold_in_plurality_pct",
            "mean_pairwise_rater_agreement_pct",
            "krippendorff_alpha_nominal",
        ):
            _require_number(detail, key, f"per_dimension[{dim}]")
    return payload


def _compute_g12_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    source = _require_mapping(payload["source"], "g12.source")
    derived = _require_mapping(source["raw_derived"], "g12.source.raw_derived")
    per_dimension = _require_mapping(
        derived["per_dimension"], "g12.source.raw_derived.per_dimension"
    )
    alphas = [
        _require_number(
            _require_mapping(per_dimension[dim], f"per_dimension[{dim}]"),
            "krippendorff_alpha_nominal",
            f"per_dimension[{dim}]",
        )
        for dim in EXPECTED_G12_DIMENSIONS
    ]
    agreements = [
        _require_number(
            _require_mapping(per_dimension[dim], f"per_dimension[{dim}]"),
            "mean_pairwise_rater_agreement_pct",
            f"per_dimension[{dim}]",
        )
        for dim in EXPECTED_G12_DIMENSIONS
    ]
    return {
        "dataset_id": _require_str(source, "dataset_id", "g12.source"),
        "access_kind": _require_str(source, "access_kind", "g12.source"),
        "raw_file": dict(_require_mapping(source["raw_file"], "g12.source.raw_file")),
        "counts": {
            "questionnaires": _require_int(derived, "questionnaires", "raw_derived"),
            "topics": _require_int(derived, "topics", "raw_derived"),
            "unique_response_pairs": _require_int(
                derived, "unique_response_pairs", "raw_derived"
            ),
            "reverse_pair_extra_rows": _require_int(
                derived, "reverse_pair_extra_rows", "raw_derived"
            ),
            "workers_unique": _require_int(derived, "workers_unique", "raw_derived"),
            "worker_slots": _require_int(derived, "worker_slots", "raw_derived"),
            "workers_per_questionnaire": _require_int(
                derived, "workers_per_questionnaire", "raw_derived"
            ),
            "judgments_per_dimension": _require_int(
                derived, "judgments_per_dimension", "raw_derived"
            ),
            "total_judgments": _require_int(derived, "total_judgments", "raw_derived"),
            "dimensions": len(EXPECTED_G12_DIMENSIONS),
        },
        "per_dimension": dict(per_dimension),
        "derived": {
            "mean_pairwise_rater_agreement_pct": round(
                sum(agreements) / len(agreements), 2
            ),
            "mean_krippendorff_alpha_nominal": round(sum(alphas) / len(alphas), 4),
            "min_krippendorff_alpha_nominal": min(alphas),
            "max_krippendorff_alpha_nominal": max(alphas),
            "quality_overall_krippendorff_alpha_nominal": _require_number(
                _require_mapping(per_dimension["quality_overall"], "quality_overall"),
                "krippendorff_alpha_nominal",
                "quality_overall",
            ),
            "raw_judgments_accounted_for": _require_int(
                derived, "total_judgments", "raw_derived"
            ),
            "g12_spearman_with_real_answers": None,
            "g12_calibration_status_preserved": _require_str(
                source,
                "g12_calibration_status_preserved",
                "g12.source",
            ),
        },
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
    if payload.get("human_correction_rate") is not None:
        raise ValueError("human_correction_rate must stay null")
    if payload.get("correction_flags_available") is not False:
        raise ValueError("correction_flags_available must stay false")
    if payload.get("is_per_image_audit_of_g26_g28_outputs") is not False:
        raise ValueError("is_per_image_audit_of_g26_g28_outputs must stay false")
    sources = _require_mapping(payload.get("sources"), "human_review.sources")
    if set(sources) != set(EXPECTED_HUMAN_SOURCE_IDS):
        raise ValueError("human_review.sources keys mismatch")
    dfood = _require_mapping(sources["dfood_tj_human_verified_chinese_meals_2026"], "dfood")
    if dfood.get("conditions_of_access") != "PUBLIC":
        raise ValueError("dfood.conditions_of_access must be PUBLIC")
    dfood_reported = _require_mapping(dfood.get("reported"), "dfood.reported")
    for key in (
        "hospital_meal_images",
        "hospitalized_diabetic_patients",
        "food_types_in_nutrition_set",
        "manual_segmentation_images",
    ):
        if _require_int(dfood_reported, key, "dfood.reported") <= 0:
            raise ValueError(f"dfood.reported.{key} must be positive")
    for key in (
        "food_weight_actually_measured",
        "hospital_nutrition_department_verified",
        "manual_polygon_annotations",
    ):
        if _require_bool(dfood_reported, key, "dfood.reported") is not True:
            raise ValueError(f"dfood.reported.{key} must be true")
    if _require_int(dfood, "dataset_size_bytes", "dfood") <= 0:
        raise ValueError("dfood.dataset_size_bytes must be positive")
    foodbd = _require_mapping(sources["foodbd_double_annotated_meals_2025"], "foodbd")
    meta = _require_mapping(foodbd.get("repository_metadata"), "foodbd.repository_metadata")
    if _require_bool(
        meta,
        "raw_file_download_blocked_by_cloudflare",
        "foodbd.repository_metadata",
    ) is not True:
        raise ValueError("foodbd raw file download blockage must be recorded as true")
    if _require_int(meta, "total_files", "foodbd.repository_metadata") != 7054:
        raise ValueError("foodbd repository total_files must be 7054")
    if _require_int(meta, "jpg_files", "foodbd.repository_metadata") != 3523:
        raise ValueError("foodbd repository jpg_files must be 3523")
    if _require_int(meta, "annotation_txt_files", "foodbd.repository_metadata") != 3523:
        raise ValueError("foodbd repository annotation_txt_files must be 3523")
    if _require_int(meta, "total_bytes", "foodbd.repository_metadata") <= 0:
        raise ValueError("foodbd repository total_bytes must be positive")
    foodbd_reported = _require_mapping(foodbd.get("reported"), "foodbd.reported")
    for key in (
        "meal_images",
        "food_classes",
        "polygon_annotations",
        "expert_nutrition_reviewed_images",
    ):
        if _require_int(foodbd_reported, key, "foodbd.reported") <= 0:
            raise ValueError(f"foodbd.reported.{key} must be positive")
    if _require_number(
        foodbd_reported,
        "second_annotator_cross_check_percent_approx",
        "foodbd.reported",
    ) <= 0:
        raise ValueError("foodbd cross-check percent must be positive")
    return payload


def _compute_human_review_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    sources = _require_mapping(payload["sources"], "human_review.sources")
    dfood = _require_mapping(sources["dfood_tj_human_verified_chinese_meals_2026"], "dfood")
    dfood_reported = dict(_require_mapping(dfood["reported"], "dfood.reported"))
    dfood_bytes = _require_int(dfood, "dataset_size_bytes", "dfood")
    dfood_derived = {
        "images_per_patient_approx": round(
            _require_int(dfood_reported, "hospital_meal_images", "dfood.reported")
            / _require_int(
                dfood_reported, "hospitalized_diabetic_patients", "dfood.reported"
            ),
            2,
        ),
        "dataset_size_gb_decimal": round(dfood_bytes / 1_000_000_000, 2),
        "dataset_size_gib": round(dfood_bytes / (1024**3), 2),
        "human_correction_rate": None,
        "correction_flags_available": False,
    }
    foodbd = _require_mapping(sources["foodbd_double_annotated_meals_2025"], "foodbd")
    foodbd_reported = dict(_require_mapping(foodbd["reported"], "foodbd.reported"))
    foodbd_meta = dict(
        _require_mapping(foodbd["repository_metadata"], "foodbd.repository_metadata")
    )
    image_count = _require_int(foodbd_reported, "meal_images", "foodbd.reported")
    annotations = _require_int(
        foodbd_reported, "polygon_annotations", "foodbd.reported"
    )
    expert_count = _require_int(
        foodbd_reported, "expert_nutrition_reviewed_images", "foodbd.reported"
    )
    cross_pct = _require_number(
        foodbd_reported,
        "second_annotator_cross_check_percent_approx",
        "foodbd.reported",
    )
    foodbd_derived = {
        "polygon_annotations_per_image": round(annotations / image_count, 2),
        "cross_checked_images_approx": round(image_count * cross_pct / 100),
        "expert_nutrition_reviewed_percent": round(
            100 * expert_count / image_count, 2
        ),
        "repository_files": _require_int(
            foodbd_meta, "total_files", "foodbd.repository_metadata"
        ),
        "repository_bytes": _require_int(
            foodbd_meta, "total_bytes", "foodbd.repository_metadata"
        ),
        "human_correction_rate": None,
        "correction_flags_available": False,
    }
    return {
        "dfood_tj": {
            "dataset_id": _require_str(dfood, "dataset_id", "dfood"),
            "access_kind": _require_str(dfood, "access_kind", "dfood"),
            "reported": dfood_reported,
            "derived": dfood_derived,
        },
        "foodbd": {
            "dataset_id": _require_str(foodbd, "dataset_id", "foodbd"),
            "access_kind": _require_str(foodbd, "access_kind", "foodbd"),
            "reported": foodbd_reported,
            "repository_metadata": foodbd_meta,
            "derived": foodbd_derived,
        },
        "combined": {
            "human_correction_rate": None,
            "correction_flags_available": False,
            "is_per_image_audit_of_g26_g28_outputs": False,
        },
    }


def compute_human_review_metrics() -> dict[str, Any]:
    return _compute_human_review_from_payload(load_human_review_proxy())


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


def run_g37_evaluation(
    *,
    sources_path: Path | None = None,
    g12_path: Path | None = None,
    human_review_path: Path | None = None,
    out_dir: Path | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    sources_file = sources_path if sources_path is not None else DEFAULT_SOURCES_PATH
    g12_file = g12_path if g12_path is not None else DEFAULT_G12_PATH
    human_file = (
        human_review_path if human_review_path is not None else DEFAULT_HUMAN_REVIEW_PATH
    )
    output_dir = out_dir if out_dir is not None else DEFAULT_OUT_DIR

    sources = load_raw_proxy_sources(sources_file)
    g12_metrics = _compute_g12_from_payload(load_g12_proxy(g12_file))
    human_metrics = _compute_human_review_from_payload(
        load_human_review_proxy(human_file)
    )

    gap_reports: dict[str, dict[str, Any]] = {
        "enterprise_canteen_history_cost_field_reduction": {
            "status": sources["gaps"][
                "enterprise_canteen_history_cost_field_reduction"
            ]["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": "prior_worksite_field_study_aggregates_unchanged",
            "g37_added_proxy_dataset_ids": [],
            "search_outcome": sources["gaps"][
                "enterprise_canteen_history_cost_field_reduction"
            ]["search_outcome"],
            "evidence": {
                "new_g37_public_enterprise_ledger_found": False,
                "enterprise_canteen_history_or_cost_for_shiheng": None,
                "field_cost_reduction_for_shiheng": None,
            },
            "note": sources["gaps"][
                "enterprise_canteen_history_cost_field_reduction"
            ]["note"],
        },
        "human_review_g26_g28": {
            "status": sources["gaps"]["human_review_g26_g28"]["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": "human_verified_measured_weight_and_double_annotated_meal_metadata",
            "g37_added_proxy_dataset_ids": list(
                sources["gaps"]["human_review_g26_g28"][
                    "g37_added_proxy_dataset_ids"
                ]
            ),
            "search_outcome": sources["gaps"]["human_review_g26_g28"][
                "search_outcome"
            ],
            "evidence": human_metrics,
            "reference_file": "data/reference/g37_human_verified_meal_proxy.json",
            "note": sources["gaps"]["human_review_g26_g28"]["note"],
        },
        "g12_human_ratings": {
            "status": sources["gaps"]["g12_human_ratings"]["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": "raw_individual_human_pairwise_rag_utility_judgments",
            "g37_added_proxy_dataset_ids": list(
                sources["gaps"]["g12_human_ratings"]["g37_added_proxy_dataset_ids"]
            ),
            "search_outcome": sources["gaps"]["g12_human_ratings"]["search_outcome"],
            "evidence": g12_metrics,
            "reference_file": "data/reference/g37_g12_crowdrag_proxy.json",
            "note": sources["gaps"]["g12_human_ratings"]["note"],
        },
        "real_household_feedback_share": {
            "status": sources["gaps"]["real_household_feedback_share"][
                "proxy_status"
            ],
            "real_data_status": "pending",
            "proxy_type": "prior_food_sharing_platform_aggregates_unchanged",
            "g37_added_proxy_dataset_ids": [],
            "search_outcome": sources["gaps"]["real_household_feedback_share"][
                "search_outcome"
            ],
            "evidence": {
                "new_g37_public_household_share_event_log_found": False,
                "share_usage_events_for_shiheng": None,
                "household_feedback_events_for_shiheng": None,
            },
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
            "mode": "public_raw_evidence_first_then_real_enterprise_or_human_replacement",
            "real_data_replacement_required": True,
            "claims_boundary": (
                "G37 新增公开原始人工 RAG 评分聚合与中国人可验证餐食/双标注餐食数据元数据, "
                "四类真实数据缺口仍保持 real_data_status=pending; 不改写 G12/G26/G28/G31/G33/G36 "
                "原报告, 不把公开代理写成真实验收结果, 不虚构人工修正率/G12 Spearman/企业台账/家庭分享事件。"
            ),
        },
        "public_proxy_sources": sources,
        "gaps": gap_reports,
        "upstream_reports": upstream,
        "notes": [
            "Independent G37 public raw/microdata follow-up; G12/G26/G28/G31/G33/G36 reports remain unchanged.",
            "All four gaps still require real enterprise, human reviewer/rater, or household data.",
            "CrowdRAG-25 raw individual votes were downloaded and aggregated locally; DFood-TJ and FoodBD were inspected via official datasheet/API metadata only because their raw files are very large or Cloudflare-gated.",
            "No cost savings, human correction rate, G12 Spearman, or household share event is invented.",
        ],
    }
    summary_path = output_dir / "summary.json"
    _write_json(summary_path, summary)
    manifest: dict[str, Any] = {
        "generated_at": generated,
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": "python -m shiheng.evaluation.g37_public_raw_proxy run",
        "inputs": {
            sources_file.name: _file_fingerprint(sources_file),
            g12_file.name: _file_fingerprint(g12_file),
            human_file.name: _file_fingerprint(human_file),
        },
        "files": {
            "summary.json": _file_fingerprint(summary_path),
        },
        "upstream_reports": upstream,
        "notes": [
            "G37 adds raw public human-judgment and human-verified meal metadata proxies without changing earlier reports.",
            "All real-data statuses remain pending; no enterprise savings, human correction rate, G12 Spearman, or household share event is invented.",
        ],
    }
    _write_json(output_dir / "manifest.json", manifest)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="build G37 raw proxy report")
    run_parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES_PATH)
    run_parser.add_argument("--g12", type=Path, default=DEFAULT_G12_PATH)
    run_parser.add_argument(
        "--human-review", type=Path, default=DEFAULT_HUMAN_REVIEW_PATH
    )
    run_parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] != "run":
        raw_args = ["run", *raw_args]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    summary = run_g37_evaluation(
        sources_path=args.sources,
        g12_path=args.g12,
        human_review_path=args.human_review,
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