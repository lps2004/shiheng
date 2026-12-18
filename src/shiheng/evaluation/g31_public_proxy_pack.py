"""G31 temporary public-proxy pack for four remaining P1 real-data gaps.

The user asked to search public data that can be used *temporarily* for four
real-data gaps and to replace it with real enterprise/human/user data later.
G31 is explicitly a temporary public-proxy package; it does not backfill
G12/G26/G28/G29/G30 and never presents proxies as real human or enterprise
results:

- Enterprise canteen history/cost/field reduction: published aggregates from a
  two-year longitudinal workplace-canteen study (Principato et al., 2023,
  Journal of Industrial Ecology) around a Winnow digital measurement
  intervention. The publisher's Supporting Information S2 xlsx returned HTTP
  403 and was not downloaded; only aggregate values reported in the article are
  stored here. This is a single Italian food-company canteen, not Shiheng's
  enterprise baseline or a controlled field experiment in China.
- Human per-image review for G26/G28: January Food Benchmark (JFB, repository
  MIT license; no separate dataset license file observed) 1,000 real food
  images with human-validated final annotations. The public
  CSV has no AI-before/human-after pairs or per-image correction flags, so it
  can only serve as a human-validated reference pack; G26/G28 human correction
  rates remain pending/null.
- G12 human ratings: RAGTruth test split (MIT, 2,700 examples with expert
  human hallucination annotations) plus HealthCLBench (CC BY-NC-SA 4.0,
  1,103 Chinese health cases / 4,931 medically reviewed rubric items). Neither
  contains five-dimension 1-5 ratings for Shiheng's 50 answers; G12 calibration
  remains awaiting_human_ratings with Spearman/passed null.
- Household feedback/share usage: public Food.com recipe-interaction mirror
  subset (698,901 interactions, 25,076 users, 160,901 recipes) as a feedback /
  engagement proxy. It has no Shiheng household data and no link-share events.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import json
import statistics
import sys
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

EVAL_VERSION = "p1-public-proxy-pack-v1"
REPORT_SCHEMA_VERSION = "g31-public-proxy-pack-v1"
SOURCES_SCHEMA_VERSION = "g31-public-proxy-sources-v1"
CANTEEN_SCHEMA_VERSION = "g31-canteen-history-cost-proxy-v1"
HUMAN_REVIEW_SCHEMA_VERSION = "g31-human-review-proxy-v1"
G12_SCHEMA_VERSION = "g31-g12-human-rating-proxy-v1"
HOUSEHOLD_SCHEMA_VERSION = "g31-household-feedback-proxy-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCES_PATH = REPO_ROOT / "data" / "reference" / "g31_public_proxy_sources.json"
DEFAULT_CANTEEN_PATH = (
    REPO_ROOT / "data" / "reference" / "g31_canteen_history_cost_proxy.json"
)
DEFAULT_HUMAN_REVIEW_PATH = (
    REPO_ROOT / "data" / "reference" / "g31_human_review_proxy.json"
)
DEFAULT_G12_PATH = REPO_ROOT / "data" / "reference" / "g31_g12_human_rating_proxy.json"
DEFAULT_HOUSEHOLD_PATH = (
    REPO_ROOT / "data" / "reference" / "g31_household_feedback_proxy.json"
)
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g31"
REQUIRED_GAP_IDS = (
    "enterprise_canteen_history_cost_field_reduction",
    "human_review_g26_g28",
    "g12_human_ratings",
    "real_household_feedback_share",
)
CANTEEN_PROXY_TYPE = "published_aggregate_longitudinal_workplace_canteen_proxy"
HUMAN_REVIEW_PROXY_TYPE = "human_validated_per_image_food_annotation_reference"
G12_PROXY_TYPE = "human_annotated_rag_corpus_plus_human_reviewed_health_rubric"
HOUSEHOLD_PROXY_TYPE = "public_recipe_user_interaction_feedback_proxy"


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


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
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


def load_public_proxy_sources(path: Path | None = None) -> dict[str, Any]:
    source_path = path if path is not None else DEFAULT_SOURCES_PATH
    payload = _read_json_object(source_path)
    if payload.get("schema_version") != SOURCES_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    datasets_raw = payload.get("proxy_datasets")
    considered_raw = payload.get("considered_not_used", [])
    gaps_raw = payload.get("gaps")
    if not isinstance(datasets_raw, list):
        raise ValueError("proxy_datasets must be a list")
    if not isinstance(considered_raw, list):
        raise ValueError("considered_not_used must be a list")
    if not isinstance(gaps_raw, list):
        raise ValueError("gaps must be a list")
    dataset_ids: list[str] = []
    used_ids: list[str] = []
    for entry in datasets_raw:
        item = _require_mapping(entry, "proxy_datasets[]")
        dataset_id = _require_str(item, "id", "proxy_datasets[]")
        if dataset_id in dataset_ids:
            raise ValueError(f"duplicate proxy dataset id {dataset_id!r}")
        dataset_ids.append(dataset_id)
        if item.get("used_by_g31") is True:
            used_ids.append(dataset_id)
    considered_ids: list[str] = []
    for entry in considered_raw:
        item = _require_mapping(entry, "considered_not_used[]")
        considered_id = _require_str(item, "id", "considered_not_used[]")
        if considered_id in considered_ids:
            raise ValueError(f"duplicate considered id {considered_id!r}")
        considered_ids.append(considered_id)
    gaps: dict[str, dict[str, Any]] = {}
    for entry in gaps_raw:
        item = _require_mapping(entry, "gaps[]")
        gap_id = _require_str(item, "id", "gaps[]")
        if gap_id not in REQUIRED_GAP_IDS:
            raise ValueError(f"unexpected gap id {gap_id!r}")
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
        proxy_ids = item.get("temporary_proxy_dataset_ids")
        if not isinstance(proxy_ids, list) or not proxy_ids:
            raise ValueError(f"gap {gap_id!r} temporary_proxy_dataset_ids missing")
        for proxy_id in proxy_ids:
            if not isinstance(proxy_id, str) or proxy_id not in used_ids:
                raise ValueError(
                    f"gap {gap_id!r} references unknown/unused dataset {proxy_id!r}"
                )
        gaps[gap_id] = {
            "proxy_status": proxy_status,
            "real_data_status": "pending",
            "temporary_proxy_dataset_ids": list(proxy_ids),
            "note": _require_str(item, "note", f"gaps[{gap_id}]"),
        }
    if set(gaps) != set(REQUIRED_GAP_IDS):
        missing = sorted(set(REQUIRED_GAP_IDS) - set(gaps))
        raise ValueError(f"proxy registry missing gap ids: {missing}")
    return {
        "manifest_path": "data/reference/g31_public_proxy_sources.json",
        "proxy_datasets_count": len(datasets_raw),
        "used_dataset_ids": sorted(used_ids),
        "considered_not_used_ids": sorted(considered_ids),
        "gaps": {gap_id: gaps[gap_id] for gap_id in REQUIRED_GAP_IDS},
        "temporary_proxy_policy": _require_str(payload, "scope_note", "sources"),
    }


def compute_canteen_metrics(published: Mapping[str, Any]) -> dict[str, Any]:
    meals_per_day = _require_number(published, "meals_served_per_day_approx", "published")
    meal_cost = _require_number(published, "approximate_cost_per_meal_eur", "published")
    baseline_kg = _require_number(
        published, "baseline_daily_waste_kg_approx", "published"
    )
    waste_2018 = _require_number(
        published, "year_2018_average_daily_waste_kg", "published"
    )
    waste_2019 = _require_number(
        published, "year_2019_average_daily_waste_kg", "published"
    )
    sales_baseline = _require_number(
        published, "waste_percent_of_sales_baseline", "published"
    )
    sales_dec_2018 = _require_number(
        published, "waste_percent_of_sales_dec_2018", "published"
    )
    sales_dec_2019 = _require_number(
        published, "waste_percent_of_sales_dec_2019", "published"
    )
    plate_2018 = _require_number(
        published, "plate_waste_kg_per_cover_2018_with_baseline", "published"
    )
    plate_2019 = _require_number(published, "plate_waste_kg_per_cover_2019", "published")
    prep_2018 = _require_number(
        published, "preparation_waste_kg_per_cover_2018_with_baseline", "published"
    )
    prep_2019 = _require_number(
        published, "preparation_waste_kg_per_cover_2019", "published"
    )
    if not (baseline_kg > waste_2018 > waste_2019 > 0):
        raise ValueError("published daily waste values must decrease across periods")
    if not (sales_baseline > sales_dec_2018 > sales_dec_2019 > 0):
        raise ValueError("published waste-to-sales percentages must decrease")
    if not (plate_2018 > plate_2019 > 0 and prep_2018 > prep_2019 > 0):
        raise ValueError("published kg/cover values must decrease")
    if meals_per_day <= 0 or meal_cost <= 0:
        raise ValueError("meals_per_day and meal_cost must be positive")
    meal_sales_eur = meals_per_day * meal_cost
    waste_cost_baseline = meal_sales_eur * sales_baseline / 100.0
    waste_cost_dec_2019 = meal_sales_eur * sales_dec_2019 / 100.0
    return {
        "daily_waste_reduction_2019_vs_2018_percent": round(
            (waste_2018 - waste_2019) / waste_2018 * 100.0, 2
        ),
        "daily_waste_reduction_2019_vs_baseline_percent": round(
            (baseline_kg - waste_2019) / baseline_kg * 100.0, 2
        ),
        "waste_to_sales_relative_reduction_dec_2019_vs_baseline_percent": round(
            (sales_baseline - sales_dec_2019) / sales_baseline * 100.0, 2
        ),
        "plate_waste_per_cover_reduction_percent": round(
            (plate_2018 - plate_2019) / plate_2018 * 100.0, 2
        ),
        "preparation_waste_per_cover_reduction_percent": round(
            (prep_2018 - prep_2019) / prep_2018 * 100.0, 2
        ),
        "illustrative_daily_meal_sales_eur": round(meal_sales_eur, 2),
        "illustrative_daily_waste_cost_baseline_eur": round(waste_cost_baseline, 2),
        "illustrative_daily_waste_cost_dec_2019_eur": round(waste_cost_dec_2019, 2),
        "illustrative_daily_waste_cost_reduction_eur": round(
            waste_cost_baseline - waste_cost_dec_2019, 2
        ),
        "illustrative_relative_cost_reduction_percent": round(
            (waste_cost_baseline - waste_cost_dec_2019) / waste_cost_baseline * 100.0, 2
        ),
    }


def load_canteen_proxy(path: Path | None = None) -> dict[str, Any]:
    proxy_path = path if path is not None else DEFAULT_CANTEEN_PATH
    payload = _read_json_object(proxy_path)
    if payload.get("schema_version") != CANTEEN_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    if payload.get("proxy_status") != (
        "temporary_proxy_in_use_until_enterprise_data"
    ):
        raise ValueError("canteen proxy must remain temporary until enterprise data")
    if payload.get("real_data_status") != "pending":
        raise ValueError("canteen real_data_status must stay pending")
    if payload.get("evidence_kind") != "published_aggregate_only":
        raise ValueError("canteen evidence_kind must be published_aggregate_only")
    raw_access = _require_mapping(payload.get("raw_data_access"), "raw_data_access")
    if raw_access.get("supporting_information_s2_xlsx") != (
        "http_403_blocked_not_downloaded"
    ):
        raise ValueError("canteen raw SI xlsx access status must record HTTP 403")
    published = _require_mapping(payload.get("published_values"), "published_values")
    derived = compute_canteen_metrics(published)
    return {
        "source_name": _require_str(payload, "source_name", "canteen"),
        "source_url": _require_str(payload, "source_url", "canteen"),
        "doi": _require_str(payload, "doi", "canteen"),
        "supporting_information_url": _require_str(
            payload, "supporting_information_url", "canteen"
        ),
        "license_note": _require_str(payload, "license_note", "canteen"),
        "accessed_date": _require_str(payload, "accessed_date", "canteen"),
        "evidence_kind": "published_aggregate_only",
        "raw_data_access": dict(raw_access),
        "enterprise_context": _require_str(payload, "enterprise_context", "canteen"),
        "intervention": _require_str(payload, "intervention", "canteen"),
        "study_period": dict(
            _require_mapping(payload.get("study_period"), "study_period")
        ),
        "published_values": dict(published),
        "derived_metrics": derived,
        "proxy_status": str(payload["proxy_status"]),
        "real_data_status": "pending",
        "usage_boundary": _require_str(payload, "usage_boundary", "canteen"),
    }


def load_human_review_proxy(path: Path | None = None) -> dict[str, Any]:
    proxy_path = path if path is not None else DEFAULT_HUMAN_REVIEW_PATH
    payload = _read_json_object(proxy_path)
    if payload.get("schema_version") != HUMAN_REVIEW_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    if payload.get("proxy_status") != (
        "temporary_proxy_in_use_until_human_review"
    ):
        raise ValueError("human-review proxy must remain temporary")
    if payload.get("real_data_status") != "pending":
        raise ValueError("human-review real_data_status must stay pending")
    summary = _require_mapping(payload.get("summary"), "human_review.summary")
    if summary.get("correction_flags_available") is not False:
        raise ValueError("JFB proxy must not claim correction flags are available")
    if summary.get("human_correction_rate") is not None:
        raise ValueError("JFB proxy must not claim a human correction rate")
    rows = _require_int(summary, "dataset_rows", "human_review.summary")
    validated = _require_int(summary, "human_validated_images", "human_review.summary")
    if rows <= 0 or not 0 <= validated <= rows:
        raise ValueError("invalid JFB human-validated counts")
    normalized_summary = dict(summary)
    normalized_summary["human_validated_rate"] = round(validated / rows, 4)
    return {
        "source_name": _require_str(payload, "source_name", "human_review"),
        "source_url": _require_str(payload, "source_url", "human_review"),
        "archive_url": _require_str(payload, "archive_url", "human_review"),
        "license": _require_str(payload, "license", "human_review"),
        "accessed_date": _require_str(payload, "accessed_date", "human_review"),
        "input_file": dict(_require_mapping(payload.get("input_file"), "input_file")),
        "summary": normalized_summary,
        "proxy_status": str(payload["proxy_status"]),
        "real_data_status": "pending",
        "usage_boundary": _require_str(payload, "usage_boundary", "human_review"),
        "human_correction_rate": None,
    }


def compute_g12_metrics(
    ragtruth_counts: Mapping[str, Any],
    health_counts: Mapping[str, Any],
) -> dict[str, Any]:
    total = _require_int(ragtruth_counts, "total", "ragtruth.counts")
    hallucinated = _require_int(ragtruth_counts, "hallucinated", "ragtruth.counts")
    conflict = _require_int(ragtruth_counts, "evident_conflict", "ragtruth.counts")
    baseless = _require_int(ragtruth_counts, "baseless_info", "ragtruth.counts")
    both = _require_int(ragtruth_counts, "both_types", "ragtruth.counts")
    if conflict + baseless - both != hallucinated:
        raise ValueError("RAGTruth hallucinated count inconsistent with label overlap")
    if not 0 <= hallucinated <= total or total <= 0:
        raise ValueError("invalid RAGTruth hallucination counts")
    by_task_raw = _require_mapping(ragtruth_counts.get("by_task"), "ragtruth.by_task")
    by_task_rates: dict[str, dict[str, Any]] = {}
    task_total = 0
    task_hallucinated = 0
    for task_name, task_raw in by_task_raw.items():
        task = _require_mapping(task_raw, task_name)
        task_n = _require_int(task, "total", f"ragtruth.by_task[{task_name}]")
        task_h = _require_int(task, "hallucinated", f"ragtruth.by_task[{task_name}]")
        if task_n <= 0 or not 0 <= task_h <= task_n:
            raise ValueError(f"invalid RAGTruth counts for task {task_name!r}")
        task_total += task_n
        task_hallucinated += task_h
        by_task_rates[str(task_name)] = {
            "total": task_n,
            "hallucinated": task_h,
            "hallucination_rate_percent": round(task_h / task_n * 100.0, 2),
        }
    if task_total != total or task_hallucinated != hallucinated:
        raise ValueError("RAGTruth by-task totals do not reconcile with overall counts")
    quality = _require_mapping(ragtruth_counts.get("quality"), "ragtruth.quality")
    quality_total = sum(_require_int(quality, key, "ragtruth.quality") for key in quality)
    if quality_total != total:
        raise ValueError("RAGTruth quality counts do not sum to total")

    rubric_items = _require_int(health_counts, "rubric_items", "healthclbench.counts")
    levels = _require_mapping(health_counts.get("levels"), "healthclbench.levels")
    level_counts = {
        key: _require_int(levels, key, "healthclbench.levels") for key in levels
    }
    if sum(level_counts.values()) != rubric_items:
        raise ValueError("HealthCLBench level counts do not sum to rubric_items")
    types = _require_mapping(health_counts.get("types"), "healthclbench.types")
    type_counts = {
        key: _require_int(types, key, "healthclbench.types") for key in types
    }
    if sum(type_counts.values()) != rubric_items:
        raise ValueError("HealthCLBench type counts do not sum to rubric_items")
    negative = type_counts.get("negative", 0)
    return {
        "ragtruth": {
            "human_hallucination_rate_percent": round(
                hallucinated / total * 100.0, 2
            ),
            "by_task_hallucination": by_task_rates,
        },
        "healthclbench": {
            "criteria_level_share_percent": {
                key: round(value / rubric_items * 100.0, 2)
                for key, value in level_counts.items()
            },
            "negative_criteria_rate_percent": round(negative / rubric_items * 100.0, 2),
        },
    }


def load_g12_proxy(path: Path | None = None) -> dict[str, Any]:
    proxy_path = path if path is not None else DEFAULT_G12_PATH
    payload = _read_json_object(proxy_path)
    if payload.get("schema_version") != G12_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    if payload.get("proxy_status") != (
        "temporary_proxy_in_use_until_human_ratings"
    ):
        raise ValueError("G12 proxy must remain temporary")
    if payload.get("real_data_status") != "pending":
        raise ValueError("G12 real_data_status must stay pending")
    ragtruth = _require_mapping(payload.get("ragtruth"), "g12.ragtruth")
    health = _require_mapping(payload.get("healthclbench"), "g12.healthclbench")
    rag_counts = _require_mapping(ragtruth.get("counts"), "g12.ragtruth.counts")
    health_counts = _require_mapping(
        health.get("counts"), "g12.healthclbench.counts"
    )
    derived = compute_g12_metrics(rag_counts, health_counts)
    return {
        "source_name": _require_str(payload, "source_name", "g12"),
        "accessed_date": _require_str(payload, "accessed_date", "g12"),
        "scope_note": _require_str(payload, "scope_note", "g12"),
        "ragtruth": {
            "source_name": _require_str(ragtruth, "source_name", "g12.ragtruth"),
            "source_url": _require_str(ragtruth, "source_url", "g12.ragtruth"),
            "mirror_url": _require_str(ragtruth, "mirror_url", "g12.ragtruth"),
            "license": _require_str(ragtruth, "license", "g12.ragtruth"),
            "split": _require_str(ragtruth, "split", "g12.ragtruth"),
            "input_file": dict(
                _require_mapping(ragtruth.get("input_file"), "ragtruth.input_file")
            ),
            "counts": dict(rag_counts),
            "derived": derived["ragtruth"],
            "usage_boundary": _require_str(ragtruth, "usage_boundary", "ragtruth"),
        },
        "healthclbench": {
            "source_name": _require_str(
                health, "source_name", "g12.healthclbench"
            ),
            "source_url": _require_str(health, "source_url", "g12.healthclbench"),
            "mirror_url": _require_str(health, "mirror_url", "g12.healthclbench"),
            "paper_url": _require_str(health, "paper_url", "g12.healthclbench"),
            "license": _require_str(health, "license", "g12.healthclbench"),
            "input_file": dict(
                _require_mapping(health.get("input_file"), "healthclbench.input_file")
            ),
            "counts": dict(health_counts),
            "reported_by_dataset_card": dict(
                _require_mapping(
                    health.get("reported_by_dataset_card"),
                    "healthclbench.reported_by_dataset_card",
                )
            ),
            "derived": derived["healthclbench"],
            "usage_boundary": _require_str(
                health, "usage_boundary", "healthclbench"
            ),
        },
        "proxy_status": str(payload["proxy_status"]),
        "real_data_status": "pending",
        "usage_boundary": _require_str(payload, "usage_boundary", "g12"),
        "real_human_calibration": {
            "status": "awaiting_human_ratings",
            "overall_spearman": None,
            "overall_passed": None,
        },
    }


def compute_household_metrics(counts: Mapping[str, Any]) -> dict[str, Any]:
    interactions = _require_int(counts, "interactions", "household.counts")
    distribution = _require_mapping(
        counts.get("rating_distribution"), "household.rating_distribution"
    )
    expected_keys = {str(score) for score in range(6)}
    if set(distribution) != expected_keys:
        raise ValueError("rating_distribution must contain keys 0..5")
    rating_counts = {
        score: _require_int(distribution, str(score), "household.rating_distribution")
        for score in range(6)
    }
    if sum(rating_counts.values()) != interactions:
        raise ValueError("household rating distribution does not sum to interactions")
    valid = sum(rating_counts[score] for score in range(1, 6))
    zero = rating_counts[0]
    if valid <= 0 or interactions <= 0:
        raise ValueError("household interactions must be positive")
    positive = rating_counts[4] + rating_counts[5]
    weighted_sum = sum(score * rating_counts[score] for score in range(1, 6))
    return {
        "valid_rating_count": valid,
        "no_star_rating_count": zero,
        "positive_4_5_count": positive,
        "five_star_count": rating_counts[5],
        "valid_rating_mean_recomputed": round(weighted_sum / valid, 3),
        "positive_4_5_rate_percent": round(positive / valid * 100.0, 2),
        "five_star_rate_percent": round(rating_counts[5] / valid * 100.0, 2),
        "no_star_rating_row_rate_percent": round(zero / interactions * 100.0, 2),
        "share_usage_events": None,
    }


def load_household_proxy(path: Path | None = None) -> dict[str, Any]:
    proxy_path = path if path is not None else DEFAULT_HOUSEHOLD_PATH
    payload = _read_json_object(proxy_path)
    if payload.get("schema_version") != HOUSEHOLD_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    if payload.get("proxy_status") != (
        "temporary_proxy_in_use_until_real_household_data"
    ):
        raise ValueError("household proxy must remain temporary")
    if payload.get("real_data_status") != "pending":
        raise ValueError("household real_data_status must stay pending")
    counts = _require_mapping(payload.get("counts"), "household.counts")
    derived = compute_household_metrics(counts)
    return {
        "source_name": _require_str(payload, "source_name", "household"),
        "source_url": _require_str(payload, "source_url", "household"),
        "mirror_url": _require_str(payload, "mirror_url", "household"),
        "license_note": _require_str(payload, "license_note", "household"),
        "accessed_date": _require_str(payload, "accessed_date", "household"),
        "input_file": dict(_require_mapping(payload.get("input_file"), "input_file")),
        "counts": dict(counts),
        "derived": derived,
        "proxy_status": str(payload["proxy_status"]),
        "real_data_status": "pending",
        "usage_boundary": _require_str(payload, "usage_boundary", "household"),
        "share_usage_events": None,
    }


def collect_original_report_status(repo_root: Path | None = None) -> dict[str, Any]:
    root = repo_root if repo_root is not None else REPO_ROOT
    g12_path = root / "eval" / "reports" / "g12" / "judge_calibration.json"
    g26_path = root / "eval" / "reports" / "g26" / "summary.json"
    g28_path = root / "eval" / "reports" / "g28" / "summary.json"
    for path in (g12_path, g26_path, g28_path):
        if not path.exists():
            raise ValueError(f"required original report missing: {path}")
    g12 = _read_json_object(g12_path)
    g26 = _read_json_object(g26_path)
    g28 = _read_json_object(g28_path)
    g12_overall = _require_mapping(g12.get("overall"), "g12.overall")
    if g12.get("status") != "awaiting_human_ratings":
        raise ValueError("G12 calibration must stay awaiting_human_ratings")
    if g12_overall.get("spearman") is not None or g12_overall.get("passed") is not None:
        raise ValueError("G12 calibration must not contain real human Spearman yet")
    snapshot: dict[str, Any] = {
        "g12": {
            "file": "eval/reports/g12/judge_calibration.json",
            "status": "awaiting_human_ratings",
            "overall_spearman": None,
            "overall_passed": None,
            "sha256": _sha256(g12_path),
        }
    }
    for name, report, path in (("g26", g26, g26_path), ("g28", g28, g28_path)):
        human_correction = _require_mapping(
            report.get("human_correction"), f"{name}.human_correction"
        )
        quantity = _require_mapping(
            report.get("quantity_metrics"), f"{name}.quantity_metrics"
        )
        if human_correction.get("status") != "pending":
            raise ValueError(f"{name} human_correction must stay pending")
        if human_correction.get("human_correction_rate") is not None:
            raise ValueError(f"{name} human_correction_rate must stay null")
        if quantity.get("status") != "not_evaluated" or quantity.get("mape") is not None:
            raise ValueError(f"{name} quantity_metrics must stay not_evaluated/null")
        snapshot[name] = {
            "file": f"eval/reports/{name}/summary.json",
            "human_correction_status": "pending",
            "human_correction_rate": None,
            "quantity_status": "not_evaluated",
            "mape": None,
            "sha256": _sha256(path),
        }
    snapshot["all_pending"] = True
    return snapshot


def build_g31_summary(
    *,
    sources: Mapping[str, Any],
    canteen: Mapping[str, Any],
    human_review: Mapping[str, Any],
    g12: Mapping[str, Any],
    household: Mapping[str, Any],
    original_reports: Mapping[str, Any],
) -> dict[str, Any]:
    gaps: dict[str, Any] = {
        "enterprise_canteen_history_cost_field_reduction": {
            "status": canteen["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": CANTEEN_PROXY_TYPE,
            "source_name": canteen["source_name"],
            "source_url": canteen["source_url"],
            "doi": canteen["doi"],
            "supporting_information_url": canteen["supporting_information_url"],
            "license_note": canteen["license_note"],
            "accessed_date": canteen["accessed_date"],
            "evidence_kind": canteen["evidence_kind"],
            "raw_data_access": canteen["raw_data_access"],
            "enterprise_context": canteen["enterprise_context"],
            "intervention": canteen["intervention"],
            "study_period": canteen["study_period"],
            "published_values": canteen["published_values"],
            "derived_metrics": canteen["derived_metrics"],
            "usage_boundary": canteen["usage_boundary"],
        },
        "human_review_g26_g28": {
            "status": human_review["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": HUMAN_REVIEW_PROXY_TYPE,
            "source_name": human_review["source_name"],
            "source_url": human_review["source_url"],
            "archive_url": human_review["archive_url"],
            "license": human_review["license"],
            "accessed_date": human_review["accessed_date"],
            "input_file": human_review["input_file"],
            "summary": human_review["summary"],
            "human_correction_rate": None,
            "usage_boundary": human_review["usage_boundary"],
        },
        "g12_human_ratings": {
            "status": g12["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": G12_PROXY_TYPE,
            "source_name": g12["source_name"],
            "accessed_date": g12["accessed_date"],
            "scope_note": g12["scope_note"],
            "ragtruth": g12["ragtruth"],
            "healthclbench": g12["healthclbench"],
            "real_human_calibration": g12["real_human_calibration"],
            "usage_boundary": g12["usage_boundary"],
        },
        "real_household_feedback_share": {
            "status": household["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": HOUSEHOLD_PROXY_TYPE,
            "source_name": household["source_name"],
            "source_url": household["source_url"],
            "mirror_url": household["mirror_url"],
            "license_note": household["license_note"],
            "accessed_date": household["accessed_date"],
            "input_file": household["input_file"],
            "counts": household["counts"],
            "derived": household["derived"],
            "share_usage_events": None,
            "usage_boundary": household["usage_boundary"],
        },
    }
    real_data_gaps = {
        "enterprise_canteen_history_cost_field_reduction": {
            "status": "pending",
            "temporary_proxy_active": True,
            "note": (
                "仅用论文公开聚合值作临时外部代理；仍需真实企业历史消耗/成本台账与现场"
                "降本对照实验，不能把意大利单企业食堂聚合值当作食衡企业基线。"
            ),
        },
        "human_review_g26_g28": {
            "status": "pending",
            "temporary_proxy_active": True,
            "note": (
                "JFB 1,000 张人工校验最终标注可作参考包，但没有 G26/G28 输出的逐张人工审核"
                "修正记录；G26/G28 人工修正率仍 pending/null。"
            ),
        },
        "g12_human_ratings": {
            "status": "pending",
            "temporary_proxy_active": True,
            "note": (
                "RAGTruth 人工幻觉标注与 HealthCLBench 医学审核 rubric 可作临时代理锚点；"
                "仍需真实评分者填写 G12 50 份五维 1-5 人工评分，Spearman 仍为 null。"
            ),
        },
        "real_household_feedback_share": {
            "status": "pending",
            "temporary_proxy_active": True,
            "note": (
                "Food.com 用户-菜谱交互可作反馈/参与代理；仍需真实家庭反馈与分享链接使用"
                "数据，公开数据没有分享链接事件。"
            ),
        },
        "existing_reports": {
            "status": "unchanged",
            "note": (
                "G12 校准仍 awaiting_human_ratings，G26/G28 的 MAPE 仍 not_evaluated/null、"
                "人工修正率仍 pending/null；G29/G30 报告保持原样。"
            ),
        },
    }
    invariants: dict[str, bool] = {
        "all_four_gaps_have_temporary_public_proxy": set(gaps) == set(REQUIRED_GAP_IDS),
        "real_enterprise_data_not_claimed": canteen["real_data_status"] == "pending",
        "real_human_ratings_not_claimed": g12["real_data_status"] == "pending",
        "real_human_review_correction_rate_not_claimed": (
            human_review["human_correction_rate"] is None
            and human_review["summary"]["human_correction_rate"] is None
        ),
        "real_household_feedback_share_not_claimed": (
            household["real_data_status"] == "pending"
            and household["share_usage_events"] is None
        ),
        "existing_g12_g26_g28_reports_remain_pending": bool(
            original_reports.get("all_pending") is True
        ),
    }
    invariants["passed"] = all(invariants.values())
    if not invariants["passed"]:
        raise ValueError(f"G31 proxy invariants failed: {invariants}")
    return {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "temporary_proxy_policy": {
            "mode": "temporary_public_proxy_first_then_enterprise_or_human_replacement",
            "real_data_replacement_required": True,
            "claims_boundary": (
                "G31 仅临时启用公开替代数据，后期仍须用真实企业数据/真实人工审核/真实人工"
                "评分/真实家庭数据替换；不得把 G31 临时代理写成真实验收结果，不改写 G12/"
                "G26/G28/G29/G30 原报告。"
            ),
        },
        "public_proxy_sources": dict(sources),
        "gaps": gaps,
        "real_data_gaps": real_data_gaps,
        "existing_reports_status": dict(original_reports),
        "invariants": invariants,
        "comparison_note": (
            "G31 对应四类真实数据缺口各启用一个临时公开代理：意大利企业食堂公开聚合值"
            "（非中国/非食衡企业、非原始每日台账）、JFB 1,000 张人工校验最终标注（非 G26/"
            "G28 人工修正记录）、RAGTruth 2,700 条人工幻觉标注 + HealthCLBench 4,931 条"
            "医学审核 rubric（非 G12 五维 1-5 人工评分）、Food.com 698,901 条用户-菜谱"
            "交互（非真实家庭、无分享链接事件）。所有代理均标注 temporary_proxy_in_use_"
            "until_*，真实数据缺口仍 pending。"
        ),
        "caveats": [
            "意大利企业食堂数据仅取自论文公开聚合值（2018-04-09 至 2019-12-21，约 490 餐/日、餐价约 5 欧元、Winnow 工具干预）；Wiley Supporting Information S2 xlsx 返回 HTTP 403 未能下载，未取得或重算原始每日台账；科学数据银行拍照编码食物浪费数据集（DOI 10.57760/sciencedb.17978）为限制性获取未下载。",
            "食堂派生成本为“约 490 餐/日 × 5 欧元/餐 × waste% of sales”的示意算术值（baseline 约 71.05 欧元/日 → 2019-12 约 14.70 欧元/日），不是企业审计财务或真实采购节省；单企业/单国家/两年观察，不能外推为食衡企业基线或因果降本。",
            "JFB 1,000 张图均为人工校验后的最终标注（meal/ingredients/macros），公开 CSV 不含 AI 原始输出、修改前后配对或逐图修正标记；human_correction_rate 仍为 null，不能回填 G26/G28 人工修正率或 MAPE。",
            "RAGTruth 为英文 RAG 测试集二分类幻觉人工标注（943/2,700=34.93%；evident conflict 469、baseless 638、both 164），不是 1-5 五维评分，也不是食衡 50 条 RAG 回答；HealthCLBench 为中文健康多轮 70 人医学团队审核 rubric（1,103 例/328 簇/4,931 条，CC BY-NC-SA 4.0 非商用），公开 CSV 无个人逐样本 1-5 评分；G12 Spearman 与 passed 仍为 null。",
            "Food.com 镜像子集 698,901 条交互（25,076 用户/160,901 菜谱，评分 0 表示无星级评论，非真实 0 分）；仅有 1-5 星与用户-菜谱交互，无分享链接/点击/转化事件，且不是食衡家庭用户；分享使用指标仍为 null。",
            "G31 原始缓存位于 gitignored eval/cache/g31_external，仓库只提交来源登记、派生参考 JSON、报告 summary/manifest 与测试；所有代理仅作临时过渡，真实数据到位后必须重新运行并替换。",
        ],
    }


def run_g31_evaluation(
    *,
    sources_path: Path | None = None,
    canteen_path: Path | None = None,
    human_review_path: Path | None = None,
    g12_path: Path | None = None,
    household_path: Path | None = None,
    out_dir: Path | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    sources_source = (
        sources_path if sources_path is not None else DEFAULT_SOURCES_PATH
    )
    canteen_source = canteen_path if canteen_path is not None else DEFAULT_CANTEEN_PATH
    human_source = (
        human_review_path if human_review_path is not None else DEFAULT_HUMAN_REVIEW_PATH
    )
    g12_source = g12_path if g12_path is not None else DEFAULT_G12_PATH
    household_source = (
        household_path if household_path is not None else DEFAULT_HOUSEHOLD_PATH
    )
    sources = load_public_proxy_sources(sources_source)
    canteen = load_canteen_proxy(canteen_source)
    human_review = load_human_review_proxy(human_source)
    g12 = load_g12_proxy(g12_source)
    household = load_household_proxy(household_source)
    original_reports = collect_original_report_status(repo_root)
    summary = build_g31_summary(
        sources=sources,
        canteen=canteen,
        human_review=human_review,
        g12=g12,
        household=household,
        original_reports=original_reports,
    )
    if out_dir is None:
        return summary

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    input_paths = {
        "g31_public_proxy_sources.json": sources_source,
        "g31_canteen_history_cost_proxy.json": canteen_source,
        "g31_human_review_proxy.json": human_source,
        "g31_g12_human_rating_proxy.json": g12_source,
        "g31_household_feedback_proxy.json": household_source,
    }
    manifest_record = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": (
            "python -m shiheng.evaluation.g31_public_proxy_pack run "
            f"--sources {sources_source.as_posix()} "
            f"--canteen {canteen_source.as_posix()} "
            f"--human-review {human_source.as_posix()} "
            f"--g12 {g12_source.as_posix()} "
            f"--household {household_source.as_posix()} "
            f"--out-dir {out_dir.as_posix()}"
        ),
        "inputs": {
            name: _file_fingerprint(path) for name, path in input_paths.items()
        },
        "files": {
            summary_path.name: _file_fingerprint(summary_path),
        },
        "notes": [
            "Independent G31 temporary public-proxy pack; G12/G26/G28/G29/G30 reports remain unchanged.",
            "All four gaps use temporary public proxies and remain pending real enterprise/human/user data.",
            "No human correction rate, G12 Spearman, enterprise baseline, or household link-share metric is invented.",
        ],
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def _parse_ingredient_names(raw_value: str) -> list[str]:
    parsed: Any = json.loads(raw_value)
    if isinstance(parsed, str):
        parsed = json.loads(parsed)
    if not isinstance(parsed, list):
        raise ValueError("ingredient_names must decode to a list")
    names: list[str] = []
    for item in parsed:
        if not isinstance(item, str):
            raise ValueError("ingredient name must be a string")
        names.append(item.strip().lower())
    return names


def prepare_jfb_proxy(
    *,
    csv_path: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("JFB csv has no rows")
    image_ids: list[str] = []
    meal_names: Counter[str] = Counter()
    ingredient_names: Counter[str] = Counter()
    ingredient_counts: list[int] = []
    calories: list[float] = []
    carbs: list[float] = []
    protein: list[float] = []
    fat: list[float] = []
    for row in rows:
        image_ids.append(str(row["image_id"]))
        meal_names[str(row["meal_name"])] += 1
        ingredient_counts.append(int(row["num_ingredients"]))
        calories.append(float(row["total_calories"]))
        carbs.append(float(row["total_carbs"]))
        protein.append(float(row["total_protein"]))
        fat.append(float(row["total_fat"]))
        for name in _parse_ingredient_names(str(row["ingredient_names"])):
            ingredient_names[name] += 1
    if len(image_ids) != len(set(image_ids)):
        raise ValueError("duplicate JFB image_id")
    summary = {
        "dataset_rows": len(rows),
        "human_validated_images": len(rows),
        "human_validated_rate": 1.0,
        "image_id_unique_count": len(set(image_ids)),
        "meal_name_unique_count": len(meal_names),
        "num_ingredients": {
            "mean": round(statistics.mean(ingredient_counts), 2),
            "median": round(statistics.median(ingredient_counts), 2),
            "min": min(ingredient_counts),
            "max": max(ingredient_counts),
            "p25": round(float(statistics.quantiles(ingredient_counts, n=4)[0]), 2),
            "p75": round(float(statistics.quantiles(ingredient_counts, n=4)[2]), 2),
        },
        "total_calories": {
            "mean": round(statistics.mean(calories), 2),
            "median": round(statistics.median(calories), 2),
            "min": round(min(calories), 2),
            "max": round(max(calories), 2),
        },
        "macros_mean": {
            "carbs": round(statistics.mean(carbs), 2),
            "protein": round(statistics.mean(protein), 2),
            "fat": round(statistics.mean(fat), 2),
        },
        "ingredient_mentions": sum(ingredient_names.values()),
        "unique_ingredient_names": len(ingredient_names),
        "top_ingredients": [
            {"name": name, "count": count}
            for name, count in ingredient_names.most_common(15)
        ],
        "correction_flags_available": False,
        "human_correction_rate": None,
    }
    payload: dict[str, Any] = {
        "schema_version": HUMAN_REVIEW_SCHEMA_VERSION,
        "dataset_kind": "human_validated_per_image_food_annotation_reference",
        "proxy_status": "temporary_proxy_in_use_until_human_review",
        "real_data_status": "pending",
        "source_name": "January Food Benchmark (JFB)",
        "source_url": "https://github.com/January-ai/food-scan-benchmarks",
        "archive_url": (
            "https://january-food-image-dataset-public.s3.amazonaws.com/"
            "food-scan-benchmark-dataset.tar.gz"
        ),
        "license": "MIT (repository license; no separate dataset license file observed)",
        "accessed_date": accessed_date,
        "acquisition_note": (
            "G31 通过 S3 Range 请求流式解压 tar.gz，仅提取首个目标 annotation CSV "
            "food_scan_bench_v1.csv（778,803 bytes），未下载 237.9 MB 图片归档。"
        ),
        "input_file": {
            "name": "food_scan_bench_v1.csv",
            **_file_fingerprint(csv_path),
        },
        "scope_note": (
            "JFB 1,000 张真实食物图片的人工校验最终标注（meal/ingredients/macros）"
            "仅作 G26/G28 人工逐张审核的临时参考包；不含 AI 原始输出或人工修正记录。"
        ),
        "summary": summary,
        "usage_boundary": (
            "仅临时替代“人工逐张审核参考集”；不是 G26/G28 人工修正率，不回填 G26/G28 报告，"
            "也不代表中国食堂或真实冰箱场景。"
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def prepare_g12_proxy(
    *,
    ragtruth_parquet: Path,
    healthclbench_csv: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    pd: Any = importlib.import_module("pandas")
    rag_df = pd.read_parquet(ragtruth_parquet)
    required = {"task_type", "quality", "hallucination_labels_processed"}
    missing = sorted(column for column in required if column not in rag_df.columns)
    if missing:
        raise ValueError(f"RAGTruth parquet missing columns: {missing}")
    conflict_values: list[int] = []
    baseless_values: list[int] = []
    for raw_label in rag_df["hallucination_labels_processed"].tolist():
        if isinstance(raw_label, dict):
            conflict_values.append(int(raw_label.get("evident_conflict") or 0))
            baseless_values.append(int(raw_label.get("baseless_info") or 0))
        else:
            conflict_values.append(0)
            baseless_values.append(0)
    conflict_mask = [value > 0 for value in conflict_values]
    baseless_mask = [value > 0 for value in baseless_values]
    hallucinated = [a or b for a, b in zip(conflict_mask, baseless_mask, strict=True)]
    both = [a and b for a, b in zip(conflict_mask, baseless_mask, strict=True)]
    task_types = [str(value) for value in rag_df["task_type"].tolist()]
    task_counts: dict[str, dict[str, int]] = {}
    for task_name in sorted(set(task_types)):
        indexes = [i for i, value in enumerate(task_types) if value == task_name]
        task_counts[task_name] = {
            "total": len(indexes),
            "hallucinated": sum(1 for i in indexes if hallucinated[i]),
        }
    quality_counts = {
        str(key): int(value)
        for key, value in sorted(
            rag_df["quality"].astype(str).value_counts().items()
        )
    }
    ragtruth = {
        "source_name": "RAGTruth",
        "source_url": "https://huggingface.co/datasets/wandb/RAGTruth-processed",
        "mirror_url": "https://hf-mirror.com/datasets/wandb/RAGTruth-processed",
        "license": "MIT",
        "split": "test",
        "input_file": {
            "name": "ragtruth-test.parquet",
            **_file_fingerprint(ragtruth_parquet),
        },
        "counts": {
            "total": len(rag_df),
            "hallucinated": sum(1 for value in hallucinated if value),
            "evident_conflict": sum(1 for value in conflict_mask if value),
            "baseless_info": sum(1 for value in baseless_mask if value),
            "both_types": sum(1 for value in both if value),
            "quality": quality_counts,
            "by_task": task_counts,
        },
        "usage_boundary": (
            "RAGTruth 仅提供英文 RAG 输出的专家二分类幻觉标注（evident conflict/"
            "baseless info），用于临时锚定 no_hallucination/evidence 风险；不是五维 1-5 "
            "人工评分，也不是食衡 RAG 回答。"
        ),
    }

    health_df = pd.read_csv(healthclbench_csv)
    required_health = {"num", "rubrics", "label", "cluster_id"}
    missing_health = sorted(
        column for column in required_health if column not in health_df.columns
    )
    if missing_health:
        raise ValueError(f"HealthCLBench csv missing columns: {missing_health}")
    levels: Counter[str] = Counter()
    types: Counter[str] = Counter()
    scenarios: Counter[str] = Counter()
    difficulties: Counter[str] = Counter()
    rubric_items = 0
    for _, row in health_df.iterrows():
        rubrics = json.loads(str(row["rubrics"]))
        if not isinstance(rubrics, list):
            raise ValueError("HealthCLBench rubrics must decode to a list")
        rubric_items += len(rubrics)
        for rubric in rubrics:
            if not isinstance(rubric, dict):
                raise ValueError("HealthCLBench rubric item must be an object")
            levels[str(rubric.get("level"))] += 1
            types[str(rubric.get("type"))] += 1
        label = json.loads(str(row["label"]))
        if not isinstance(label, dict):
            raise ValueError("HealthCLBench label must decode to an object")
        scenarios[str(label.get("medical_scenario"))] += 1
        difficulties[str(label.get("primary_context_difficulty"))] += 1
    healthclbench = {
        "source_name": "HealthCLBench",
        "source_url": "https://huggingface.co/datasets/AQ-MedAI/HealthCLBench",
        "mirror_url": "https://hf-mirror.com/datasets/AQ-MedAI/HealthCLBench",
        "paper_url": "https://arxiv.org/abs/2611.22362",
        "license": "CC BY-NC-SA 4.0",
        "input_file": {
            "name": "healthclbench.csv",
            **_file_fingerprint(healthclbench_csv),
        },
        "counts": {
            "cases": len(health_df),
            "clusters": int(health_df["cluster_id"].nunique()),
            "rubric_items": rubric_items,
            "levels": {
                level: int(levels.get(level, 0)) for level in ("P0", "P1", "P2")
            },
            "types": {
                "positive": int(types.get("positive", 0)),
                "negative": int(types.get("negative", 0)),
            },
            "medical_scenarios": {
                str(key): int(value) for key, value in sorted(scenarios.items())
            },
            "context_difficulties": {
                str(key): int(value) for key, value in sorted(difficulties.items())
            },
        },
        "reported_by_dataset_card": {
            "medical_team_size": 70,
            "quality_control_sample_percent": 25,
            "acceptance_sample_percent": 10,
        },
        "usage_boundary": (
            "HealthCLBench 是中文健康多轮情境 benchmark，70 人医学团队标注/修订案例与 "
            "rubric，独立团队复核 25% 质控与 10% 验收样本；公开 CSV 提供案例、场景与 rubric，"
            "不含食衡 50 条回答的人工 1-5 评分；仅作健康领域人工审核 rubric 结构代理。"
        ),
    }
    payload: dict[str, Any] = {
        "schema_version": G12_SCHEMA_VERSION,
        "dataset_kind": "human_annotated_rag_corpus_plus_human_reviewed_health_rubric",
        "proxy_status": "temporary_proxy_in_use_until_human_ratings",
        "real_data_status": "pending",
        "source_name": "RAGTruth test split + HealthCLBench",
        "accessed_date": accessed_date,
        "scope_note": (
            "G12 真实人工评分仍待真实评分者填写 50 份五维 1-5 评分；G31 仅临时启用公开"
            "人工标注 RAG 测试集与中文健康医学审核 rubric 作为代理锚点。"
        ),
        "ragtruth": ragtruth,
        "healthclbench": healthclbench,
        "usage_boundary": (
            "RAGTruth 二分类幻觉人工标注与 HealthCLBench 医学审核 rubric 均不是 G12 真实"
            "人工五维评分；不计算也不宣称 Judge-人工 Spearman ≥0.70，G12 校准仍为 "
            "awaiting_human_ratings。"
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def prepare_household_proxy(
    *,
    parquet_path: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    pd: Any = importlib.import_module("pandas")
    frame = pd.read_parquet(parquet_path)
    required = {"user_id", "recipe_id", "date", "rating"}
    missing = sorted(column for column in required if column not in frame.columns)
    if missing:
        raise ValueError(f"Food.com parquet missing columns: {missing}")
    rating_counts = {
        str(score): int((frame["rating"] == score).sum()) for score in range(6)
    }
    unknown_rating_count = int(
        (frame["rating"].notna() & ~frame["rating"].isin(range(6))).sum()
    )
    if unknown_rating_count:
        raise ValueError("Food.com parquet contains ratings outside 0..5")
    user_counts = frame.groupby("user_id").size()
    counts = {
        "interactions": len(frame),
        "unique_users": int(frame["user_id"].nunique()),
        "unique_recipes": int(frame["recipe_id"].nunique()),
        "date_min": str(frame["date"].min()),
        "date_max": str(frame["date"].max()),
        "rating_distribution": rating_counts,
        "user_interactions": {
            "mean": round(float(user_counts.mean()), 2),
            "median": round(float(user_counts.median()), 2),
            "p95": round(float(user_counts.quantile(0.95)), 2),
            "max": int(user_counts.max()),
        },
    }
    payload: dict[str, Any] = {
        "schema_version": HOUSEHOLD_SCHEMA_VERSION,
        "dataset_kind": "public_recipe_user_interaction_feedback_proxy",
        "proxy_status": "temporary_proxy_in_use_until_real_household_data",
        "real_data_status": "pending",
        "source_name": (
            "Food.com Recipes and User Interactions (public mirror subset "
            "peterpeeterspeter/recipe-interactions)"
        ),
        "source_url": "https://cseweb.ucsd.edu/~jmcauley/datasets.html",
        "mirror_url": (
            "https://hf-mirror.com/datasets/peterpeeterspeter/recipe-interactions"
        ),
        "license_note": (
            "原数据来自 UCSD/Kaggle Food.com research dataset；HF 镜像卡未声明单独许可，"
            "G31 仅保留派生统计与指纹，不再分发原始交互行，仅作非商业研究代理。"
        ),
        "accessed_date": accessed_date,
        "input_file": {
            "name": "recipe-interactions-train.parquet",
            **_file_fingerprint(parquet_path),
        },
        "scope_note": (
            "G31 用公开 Food.com 用户-菜谱 1-5 星与交互记录临时替代家庭反馈/参与；"
            "评分 0 表示无星级评论（不当作 0 分），数据不是食衡家庭，也没有分享链接事件。"
        ),
        "counts": counts,
        "usage_boundary": (
            "仅作家庭反馈与使用活跃度的公开行为代理；不能替代真实家庭口味反馈、分享链接"
            "访问/复制/转化数据，share_usage_events 仍为 null。"
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="build temporary public-proxy report")
    run_parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES_PATH)
    run_parser.add_argument("--canteen", type=Path, default=DEFAULT_CANTEEN_PATH)
    run_parser.add_argument("--human-review", type=Path, default=DEFAULT_HUMAN_REVIEW_PATH)
    run_parser.add_argument("--g12", type=Path, default=DEFAULT_G12_PATH)
    run_parser.add_argument("--household", type=Path, default=DEFAULT_HOUSEHOLD_PATH)
    run_parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)

    jfb_parser = subparsers.add_parser(
        "prepare-jfb", help="derive JFB human-review proxy JSON from CSV"
    )
    jfb_parser.add_argument("--csv", type=Path, required=True)
    jfb_parser.add_argument("--out", type=Path, default=DEFAULT_HUMAN_REVIEW_PATH)

    g12_parser = subparsers.add_parser(
        "prepare-g12", help="derive G12 proxy JSON from RAGTruth/HealthCLBench caches"
    )
    g12_parser.add_argument("--ragtruth-parquet", type=Path, required=True)
    g12_parser.add_argument("--healthclbench-csv", type=Path, required=True)
    g12_parser.add_argument("--out", type=Path, default=DEFAULT_G12_PATH)

    household_parser = subparsers.add_parser(
        "prepare-household", help="derive Food.com household proxy JSON from parquet"
    )
    household_parser.add_argument("--parquet", type=Path, required=True)
    household_parser.add_argument("--out", type=Path, default=DEFAULT_HOUSEHOLD_PATH)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] not in {
        "run",
        "prepare-jfb",
        "prepare-g12",
        "prepare-household",
    }:
        raw_args = ["run", *raw_args]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    if args.command == "prepare-jfb":
        payload = prepare_jfb_proxy(csv_path=args.csv, out_path=args.out)
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "rows": payload["summary"]["dataset_rows"],
                    "human_validated_images": payload["summary"][
                        "human_validated_images"
                    ],
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "prepare-g12":
        payload = prepare_g12_proxy(
            ragtruth_parquet=args.ragtruth_parquet,
            healthclbench_csv=args.healthclbench_csv,
            out_path=args.out,
        )
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "ragtruth_total": payload["ragtruth"]["counts"]["total"],
                    "ragtruth_hallucinated": payload["ragtruth"]["counts"][
                        "hallucinated"
                    ],
                    "healthclbench_cases": payload["healthclbench"]["counts"][
                        "cases"
                    ],
                    "healthclbench_rubric_items": payload["healthclbench"]["counts"][
                        "rubric_items"
                    ],
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "prepare-household":
        payload = prepare_household_proxy(parquet_path=args.parquet, out_path=args.out)
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "interactions": payload["counts"]["interactions"],
                    "unique_users": payload["counts"]["unique_users"],
                    "unique_recipes": payload["counts"]["unique_recipes"],
                },
                ensure_ascii=False,
            )
        )
        return 0

    summary = run_g31_evaluation(
        sources_path=args.sources,
        canteen_path=args.canteen,
        human_review_path=args.human_review,
        g12_path=args.g12,
        household_path=args.household,
        out_dir=args.out_dir,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "temporary_proxy_gaps": sorted(summary["gaps"]),
                "canteen_illustrative_daily_cost_reduction_eur": summary["gaps"][
                    "enterprise_canteen_history_cost_field_reduction"
                ]["derived_metrics"]["illustrative_daily_waste_cost_reduction_eur"],
                "human_validated_images": summary["gaps"]["human_review_g26_g28"][
                    "summary"
                ]["human_validated_images"],
                "ragtruth_hallucination_rate_percent": summary["gaps"][
                    "g12_human_ratings"
                ]["ragtruth"]["derived"]["human_hallucination_rate_percent"],
                "household_positive_rate_percent": summary["gaps"][
                    "real_household_feedback_share"
                ]["derived"]["positive_4_5_rate_percent"],
                "passed": summary["invariants"]["passed"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())