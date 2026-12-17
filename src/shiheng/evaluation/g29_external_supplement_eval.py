"""G29 external-data supplement evaluation for vision food/grams estimation.

This is an independent external supplement, never a rewrite of G26/G28:

- Nutrition5k single-ingredient overhead dishes (20 images across 10 catalog
  foods) with measured ingredient grams from public dish metadata;
- two independently sourced Wikimedia Commons raw pork-tenderloin photos to
  cover the ``pork_loin`` catalog food missing from G26/G28.

It reuses the production vision prompt, upload guardrails, G28 parser and
aggregation, and the same NVIDIA free API client contract (one call per image,
no retries). Images stay in the gitignored ``eval/cache/g29_external`` cache
and are verified by sha256/byte length before any model call.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shiheng.ai.ollama import OpenAICompatibleVisionClient
from shiheng.ai.ports import VisionClient
from shiheng.ai.vision import (
    VISION_SYSTEM,
    aggregate_vision_extraction,
    build_vision_prompt,
    parse_vision_extraction,
    validate_image_upload,
)
from shiheng.ai.vision_contracts import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    MAX_IMAGE_BYTES,
    VISION_PROMPT_VERSION,
    VISION_SCHEMA_VERSION,
    ImageMime,
    InventoryPhotoUpload,
)
from shiheng.api.config import Settings
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.shared.errors import AIOutputInvalidError, AIUnavailableError

EVAL_VERSION = "p1-external-supplement-eval-v1"
REPORT_SCHEMA_VERSION = "g29-external-supplement-v1"
WEIGHED_SCHEMA_VERSION = "g29-weighed-eval-v1"
PORK_LOIN_SCHEMA_VERSION = "g29-pork-loin-public-images-v1"
EXTERNAL_SOURCES_SCHEMA_VERSION = "g29-external-sources-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
WEIGHED_MANIFEST_PATH = REPO_ROOT / "data" / "reference" / "g29_nutrition5k_weighed_subset.json"
PORK_LOIN_MANIFEST_PATH = (
    REPO_ROOT / "data" / "reference" / "g29_pork_loin_public_images.json"
)
EXTERNAL_SOURCES_PATH = REPO_ROOT / "data" / "reference" / "g29_external_sources.json"
DEFAULT_IMAGES_DIR = REPO_ROOT / "eval" / "cache" / "g29_external"
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g29"
PREDICTION_FIELDS = (
    "subset",
    "case_id",
    "image_file",
    "scene",
    "status",
    "expected_food_ids",
    "expected_grams",
    "predicted_food_ids",
    "predicted_grams",
    "tp",
    "fp",
    "fn",
    "exact_set_match",
    "expected_items_json",
    "predicted_items_json",
    "unknown_food_ids",
    "latency_ms",
    "model",
    "provider",
    "error",
)


class WeighedCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^G29-W-\d{3}$")
    image_file: str = Field(pattern=r"^[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp)$")
    download_url: str = Field(pattern=r"^https?://")
    source_dish_id: str = Field(min_length=1)
    source_metadata_file: str = Field(min_length=1)
    source_ingredient_name: str = Field(min_length=1)
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    image_bytes: int = Field(gt=0, le=MAX_IMAGE_BYTES)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    scene: str = Field(min_length=1)
    expected_food_id: str = Field(min_length=1, max_length=64)
    expected_grams: float = Field(gt=0, le=5000)
    annotation_note: str = Field(min_length=1)


class WeighedManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["g29-weighed-eval-v1"]
    dataset_kind: Literal["public_weighed_single_ingredient_subset"]
    asset_origin: Literal["public_real_photo_with_measured_mass"]
    ai_generated: Literal[False] = False
    accessed_date: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    source_url: str = Field(pattern=r"^https?://")
    paper_url: str = Field(pattern=r"^https?://")
    license: str = Field(min_length=1)
    scope_note: str = Field(min_length=1)
    selection_rule: str = Field(min_length=1)
    license_note: str = Field(min_length=1)
    cases: list[WeighedCase] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _unique_cases_files_and_foods(self) -> WeighedManifest:
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate case id")
        files = [case.image_file for case in self.cases]
        if len(files) != len(set(files)):
            raise ValueError("duplicate image_file")
        dishes = [case.source_dish_id for case in self.cases]
        if len(dishes) != len(set(dishes)):
            raise ValueError("duplicate source_dish_id")
        return self


class PorkLoinCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^G29-P-\d{3}$")
    image_file: str = Field(pattern=r"^[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp)$")
    download_url: str = Field(pattern=r"^https?://")
    source_page_url: str = Field(pattern=r"^https?://")
    source_file_url: str = Field(pattern=r"^https?://")
    author: str = Field(min_length=1)
    license: str = Field(min_length=1)
    retrieval_note: str = Field(min_length=1)
    scene: str = Field(min_length=1)
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    image_bytes: int = Field(gt=0, le=MAX_IMAGE_BYTES)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    expected_food_id: Literal["pork_loin"]
    annotation_note: str = Field(min_length=1)


class PorkLoinManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["g29-pork-loin-public-images-v1"]
    dataset_kind: Literal["public_real_photo_supplement"]
    asset_origin: Literal["public_real_photo"]
    ai_generated: Literal[False] = False
    accessed_date: str = Field(min_length=1)
    scope_note: str = Field(min_length=1)
    license_note: str = Field(min_length=1)
    cases: list[PorkLoinCase] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _unique_cases_files_and_sources(self) -> PorkLoinManifest:
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate case id")
        files = [case.image_file for case in self.cases]
        if len(files) != len(set(files)):
            raise ValueError("duplicate image_file")
        pages = [case.source_page_url for case in self.cases]
        if len(pages) != len(set(pages)):
            raise ValueError("duplicate source_page_url")
        return self


def load_weighed_manifest(path: Path | None = None) -> WeighedManifest:
    manifest_path = path if path is not None else WEIGHED_MANIFEST_PATH
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = WeighedManifest.model_validate(payload)
    if manifest.schema_version != WEIGHED_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {manifest.schema_version!r}")
    return manifest


def load_pork_loin_manifest(path: Path | None = None) -> PorkLoinManifest:
    manifest_path = path if path is not None else PORK_LOIN_MANIFEST_PATH
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = PorkLoinManifest.model_validate(payload)
    if manifest.schema_version != PORK_LOIN_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {manifest.schema_version!r}")
    return manifest


def load_external_registry_summary(path: Path | None = None) -> dict[str, Any]:
    registry_path = path if path is not None else EXTERNAL_SOURCES_PATH
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("external source registry must be a JSON object")
    if payload.get("schema_version") != EXTERNAL_SOURCES_SCHEMA_VERSION:
        raise ValueError(f"unsupported external registry: {payload.get('schema_version')!r}")
    datasets = payload.get("external_datasets")
    canteen_sources = payload.get("public_canteen_sources")
    unresolved = payload.get("unresolved_real_data")
    if not isinstance(datasets, list) or not isinstance(canteen_sources, list):
        raise ValueError("external registry lists missing")
    if not isinstance(unresolved, list):
        raise ValueError("unresolved_real_data list missing")
    used_dataset_ids: list[str] = []
    for dataset in datasets:
        if not isinstance(dataset, dict):
            raise ValueError("invalid external dataset entry")
        if dataset.get("used_by_g29") is True and isinstance(dataset.get("id"), str):
            used_dataset_ids.append(dataset["id"])
    unresolved_ids: list[str] = []
    for item in unresolved:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("invalid unresolved_real_data entry")
        unresolved_ids.append(item["id"])
    return {
        "manifest_path": "data/reference/g29_external_sources.json",
        "external_datasets_count": len(datasets),
        "used_dataset_ids": sorted(used_dataset_ids),
        "public_canteen_sources_count": len(canteen_sources),
        "unresolved_real_data_ids": sorted(unresolved_ids),
        "note": (
            "公开称重数据集已用于 G29 外部子集；公共食堂采购/菜单仅作参考；"
            "真实企业基线与人工逐张审核不能由联网搜索替代，仍保持未评估/待人工。"
        ),
    }


def _mime_for_filename(filename: str) -> ImageMime:
    lower = filename.lower()
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".webp"):
        return "image/webp"
    raise ValueError(f"unsupported image filename suffix: {filename}")


def _load_case_image(
    *,
    case_id: str,
    image_file: str,
    image_bytes: int,
    image_sha256: str,
    download_url: str,
    images_dir: Path,
) -> tuple[bytes, ImageMime]:
    path = images_dir / image_file
    if not path.is_file():
        raise ValueError(
            f"case {case_id} image missing from local cache: {path} "
            f"(download_url: {download_url})"
        )
    data = path.read_bytes()
    if len(data) != image_bytes:
        raise ValueError(
            f"case {case_id} image bytes mismatch: expected {image_bytes}, got {len(data)}"
        )
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != image_sha256:
        raise ValueError(
            f"case {case_id} image sha256 mismatch: expected {image_sha256}, got {actual_sha}"
        )
    mime_type = _mime_for_filename(image_file)
    upload = InventoryPhotoUpload(
        filename=image_file,
        mime_type=mime_type,
        image_base64=base64.b64encode(data).decode("ascii"),
    )
    validated = validate_image_upload(upload, max_bytes=MAX_IMAGE_BYTES)
    return validated, mime_type


def _ratio(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 4)


def _f1(precision: float, recall: float) -> float:
    if precision + recall == 0:
        return 0.0
    return round(2 * precision * recall / (precision + recall), 4)


def _percentile(values: list[int], quantile: float) -> int:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile requires non-empty values")
    index = max(0, min(len(ordered) - 1, int(quantile * len(ordered) + 0.999999) - 1))
    return ordered[index]


def _evaluate_case(
    *,
    subset: str,
    case_id: str,
    image_file: str,
    scene: str,
    image_sha256: str,
    image_bytes: int,
    expected_food_id: str,
    expected_grams: float | None,
    client: VisionClient,
    bytes_payload: bytes,
    mime_type: ImageMime,
    system: str,
    user: str,
    catalog: Catalog,
    confidence_threshold: float,
) -> dict[str, Any]:
    error: str | None = None
    latency_ms: int | None = None
    model: str | None = None
    provider: str | None = None
    predicted: list[dict[str, Any]] = []
    unknown_food_ids: list[str] = []
    status: Literal["ok", "api_error", "schema_error", "unknown_food"] = "ok"
    try:
        response = client.analyze(
            image_bytes=bytes_payload,
            mime_type=mime_type,
            system=system,
            user=user,
        )
        latency_ms = response.latency_ms
        model = response.model
        provider = response.provider
    except AIUnavailableError as exc:
        status = "api_error"
        error = str(exc)[:500]
        model = getattr(client, "model", None)
        provider = getattr(client, "provider", None)
    else:
        try:
            extraction = parse_vision_extraction(response.text)
            items, unknown_food_ids = aggregate_vision_extraction(
                extraction,
                catalog,
                confidence_threshold=confidence_threshold,
            )
            predicted = [item.model_dump(mode="json") for item in items]
        except AIOutputInvalidError as exc:
            message = str(exc)
            status = (
                "unknown_food"
                if "no known catalog foods" in message or "unknown food:" in message
                else "schema_error"
            )
            error = message[:500]

    expected_ids = {expected_food_id}
    predicted_ids = {item["food_id"] for item in predicted}
    tp = sorted(expected_ids & predicted_ids)
    fp = sorted(predicted_ids - expected_ids)
    fn = sorted(expected_ids - predicted_ids)
    predicted_by_id = {item["food_id"]: item for item in predicted}
    predicted_item = predicted_by_id.get(expected_food_id)
    predicted_grams: float | None = None
    absolute_error_grams: float | None = None
    ape_percent: float | None = None
    if predicted_item is not None:
        predicted_grams = float(predicted_item["grams"])
        if expected_grams is not None:
            absolute_error_grams = round(abs(predicted_grams - expected_grams), 3)
            ape_percent = round(
                abs(predicted_grams - expected_grams) / expected_grams * 100, 2
            )
    expected_items = [
        {"food_id": expected_food_id, "grams": expected_grams}
    ]
    return {
        "subset": subset,
        "case_id": case_id,
        "image_file": image_file,
        "scene": scene,
        "status": status,
        "error": error,
        "image_sha256": image_sha256,
        "image_bytes": image_bytes,
        "expected_items": expected_items,
        "predicted_items": predicted,
        "unknown_food_ids": unknown_food_ids,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "exact_set_match": status == "ok" and predicted_ids == expected_ids,
        "grams_check": (
            {
                "food_id": expected_food_id,
                "expected_grams": expected_grams,
                "predicted_grams": predicted_grams,
                "absolute_error_grams": absolute_error_grams,
                "ape_percent": ape_percent,
            }
            if expected_grams is not None
            else None
        ),
        "latency_ms": latency_ms,
        "model": model,
        "provider": provider,
    }


def _food_metrics(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    tp_total = sum(len(result["tp"]) for result in case_results)
    fp_total = sum(len(result["fp"]) for result in case_results)
    fn_total = sum(len(result["fn"]) for result in case_results)
    micro_precision = _ratio(tp_total, tp_total + fp_total)
    micro_recall = _ratio(tp_total, tp_total + fn_total)
    micro_f1 = _f1(micro_precision, micro_recall)
    per_food: dict[str, dict[str, int]] = {}
    for result in case_results:
        for expected_food in result["expected_items"]:
            food_id = expected_food["food_id"]
            per_food.setdefault(
                food_id,
                {"expected": 0, "predicted": 0, "tp": 0, "fp": 0, "fn": 0},
            )["expected"] += 1
        for food_id in {item["food_id"] for item in result["predicted_items"]}:
            per_food.setdefault(
                food_id,
                {"expected": 0, "predicted": 0, "tp": 0, "fp": 0, "fn": 0},
            )["predicted"] += 1
        for food_id in result["tp"]:
            per_food[food_id]["tp"] += 1
        for food_id in result["fp"]:
            per_food[food_id]["fp"] += 1
        for food_id in result["fn"]:
            per_food[food_id]["fn"] += 1
    rows: list[dict[str, Any]] = []
    for food_id in sorted(per_food):
        counts = per_food[food_id]
        precision = _ratio(counts["tp"], counts["tp"] + counts["fp"])
        recall = _ratio(counts["tp"], counts["tp"] + counts["fn"])
        rows.append(
            {
                "food_id": food_id,
                "expected_count": counts["expected"],
                "predicted_count": counts["predicted"],
                "tp": counts["tp"],
                "fp": counts["fp"],
                "fn": counts["fn"],
                "precision": precision,
                "recall": recall,
                "f1": _f1(precision, recall),
            }
        )
    supported_f1 = [row["f1"] for row in rows if row["expected_count"] > 0]
    macro_f1 = round(sum(supported_f1) / len(supported_f1), 4) if supported_f1 else 0.0
    exact_matches = sum(1 for result in case_results if result["exact_set_match"])
    return {
        "micro": {
            "precision": micro_precision,
            "recall": micro_recall,
            "f1": micro_f1,
            "tp": tp_total,
            "fp": fp_total,
            "fn": fn_total,
        },
        "macro_f1_expected_foods": macro_f1,
        "exact_set_match_count": exact_matches,
        "exact_set_match_rate": _ratio(exact_matches, len(case_results)),
        "per_food": rows,
    }


def _quantity_metrics(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    checks = [
        result["grams_check"]
        for result in case_results
        if result.get("grams_check") is not None
    ]
    matched_checks = [check for check in checks if check["predicted_grams"] is not None]
    apes = [float(check["ape_percent"]) for check in matched_checks]
    abs_errors = [float(check["absolute_error_grams"]) for check in matched_checks]
    total = len(checks)
    matched = len(matched_checks)
    if not apes:
        return {
            "status": "not_evaluated",
            "labeled_cases": total,
            "matched_cases": matched,
            "unmatched_cases": total - matched,
            "coverage_rate": _ratio(matched, total),
            "mape_percent_matched_only": None,
            "mae_grams_matched_only": None,
            "median_ape_percent_matched_only": None,
            "max_ape_percent_matched_only": None,
            "note": (
                "no expected food was predicted correctly; MAPE is not defined; "
                "coverage_rate shows how many labeled cases had a matched food"
            ),
        }
    return {
        "status": "evaluated_matched_only",
        "labeled_cases": total,
        "matched_cases": matched,
        "unmatched_cases": total - matched,
        "coverage_rate": _ratio(matched, total),
        "mape_percent_matched_only": round(statistics.mean(apes), 2),
        "mae_grams_matched_only": round(statistics.mean(abs_errors), 3),
        "median_ape_percent_matched_only": round(statistics.median(apes), 2),
        "max_ape_percent_matched_only": max(apes),
        "note": (
            "MAPE/MAE only over cases where the expected single food_id appears in "
            "predicted items; missing/wrong-food cases are reported via "
            "unmatched_cases and coverage_rate instead of being hidden or assigned "
            "an arbitrary imputed error"
        ),
    }


def _latency_summary(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [
        result["latency_ms"]
        for result in case_results
        if isinstance(result["latency_ms"], int)
    ]
    if not latencies:
        return {"mean": None, "median": None, "p95": None, "max": None, "samples": 0}
    return {
        "mean": round(statistics.mean(latencies), 1),
        "median": round(statistics.median(latencies), 1),
        "p95": _percentile(latencies, 0.95),
        "max": max(latencies),
        "samples": len(latencies),
    }


def _status_summary(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts: dict[str, int] = defaultdict(int)
    for result in case_results:
        status_counts[result["status"]] += 1
    total = len(case_results)
    api_failures = status_counts.get("api_error", 0)
    schema_failures = status_counts.get("schema_error", 0)
    unknown_failures = status_counts.get("unknown_food", 0)
    ignored_unknown_cases = sum(
        1 for result in case_results if result["unknown_food_ids"]
    )
    ignored_unknown_total = sum(len(result["unknown_food_ids"]) for result in case_results)
    return {
        "total_cases": total,
        "ok_cases": status_counts.get("ok", 0),
        "api_error_cases": api_failures,
        "schema_error_cases": schema_failures,
        "unknown_food_cases": unknown_failures,
        "api_failure_rate": _ratio(api_failures, total),
        "schema_failure_rate": _ratio(schema_failures, total),
        "unknown_food_rate": _ratio(unknown_failures, total),
        "invalid_output_rate": _ratio(schema_failures + unknown_failures, total),
        "ignored_unknown_food_cases": ignored_unknown_cases,
        "ignored_unknown_food_ids_total": ignored_unknown_total,
    }


def build_summary(
    weighed_manifest: WeighedManifest,
    weighed_results: list[dict[str, Any]],
    pork_manifest: PorkLoinManifest,
    pork_results: list[dict[str, Any]],
    *,
    registry_summary: dict[str, Any],
    provider: str,
    model: str,
    confidence_threshold: float,
) -> dict[str, Any]:
    weighed_status = _status_summary(weighed_results)
    weighed_food = _food_metrics(weighed_results)
    weighed_quantity = _quantity_metrics(weighed_results)
    weighed_latency = _latency_summary(weighed_results)
    weighed_predicted_items = [
        item for result in weighed_results for item in result["predicted_items"]
    ]
    weighed_low_confidence = sum(
        1 for item in weighed_predicted_items if item["requires_confirmation"]
    )

    pork_status = _status_summary(pork_results)
    pork_food = _food_metrics(pork_results)
    pork_predicted_items = [
        item for result in pork_results for item in result["predicted_items"]
    ]
    pork_low_confidence = sum(
        1 for item in pork_predicted_items if item["requires_confirmation"]
    )
    invariants = {
        "weighed_manifest_is_real_measured_data": (
            weighed_manifest.dataset_kind == "public_weighed_single_ingredient_subset"
            and weighed_manifest.asset_origin == "public_real_photo_with_measured_mass"
            and weighed_manifest.ai_generated is False
        ),
        "pork_loin_manifest_is_real_photo": (
            pork_manifest.dataset_kind == "public_real_photo_supplement"
            and pork_manifest.asset_origin == "public_real_photo"
            and pork_manifest.ai_generated is False
        ),
        "all_images_hash_verified": True,
        "all_cases_processed": (
            len(weighed_results) == len(weighed_manifest.cases)
            and len(pork_results) == len(pork_manifest.cases)
        ),
        "single_call_per_image": True,
    }
    invariants["passed"] = all(invariants.values())
    return {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "external_registry": registry_summary,
        "weighed_external_dataset": {
            "manifest_path": "data/reference/g29_nutrition5k_weighed_subset.json",
            "source_name": weighed_manifest.source_name,
            "source_url": weighed_manifest.source_url,
            "paper_url": weighed_manifest.paper_url,
            "license": weighed_manifest.license,
            "dataset_kind": weighed_manifest.dataset_kind,
            "asset_origin": weighed_manifest.asset_origin,
            "ai_generated": weighed_manifest.ai_generated,
            "accessed_date": weighed_manifest.accessed_date,
            "cases_count": len(weighed_manifest.cases),
            "scope_note": weighed_manifest.scope_note,
            "selection_rule": weighed_manifest.selection_rule,
            "license_note": weighed_manifest.license_note,
            "images_redistributed_in_repo": False,
        },
        "model": {
            "provider": provider,
            "model": model,
            "prompt_version": VISION_PROMPT_VERSION,
            "vision_schema_version": VISION_SCHEMA_VERSION,
            "confidence_threshold": confidence_threshold,
            "call_policy": "single_call_per_image_no_retry",
        },
        "case_status": weighed_status,
        "food_metrics": weighed_food,
        "quantity_metrics": weighed_quantity,
        "confidence_metrics": {
            "threshold": confidence_threshold,
            "predicted_items": len(weighed_predicted_items),
            "low_confidence_items": weighed_low_confidence,
            "low_confidence_rate": _ratio(
                weighed_low_confidence, len(weighed_predicted_items)
            ),
        },
        "latency_ms": weighed_latency,
        "pork_loin_supplement": {
            "manifest_path": "data/reference/g29_pork_loin_public_images.json",
            "dataset_kind": pork_manifest.dataset_kind,
            "asset_origin": pork_manifest.asset_origin,
            "ai_generated": pork_manifest.ai_generated,
            "accessed_date": pork_manifest.accessed_date,
            "cases_count": len(pork_manifest.cases),
            "scope_note": pork_manifest.scope_note,
            "license_note": pork_manifest.license_note,
            "images_redistributed_in_repo": False,
            "case_status": pork_status,
            "food_metrics": pork_food,
            "confidence_metrics": {
                "threshold": confidence_threshold,
                "predicted_items": len(pork_predicted_items),
                "low_confidence_items": pork_low_confidence,
                "low_confidence_rate": _ratio(
                    pork_low_confidence, len(pork_predicted_items)
                ),
            },
            "quantity_metrics": {
                "status": "not_evaluated",
                "mape": None,
                "labeled_items": 0,
                "note": "Wikimedia Commons 公开图没有称重克重真值; MAPE 不伪造",
            },
            "human_correction": {
                "status": "pending",
                "reviewed_cases": 0,
                "total_cases": len(pork_manifest.cases),
                "pending_cases": len(pork_manifest.cases),
                "human_correction_rate": None,
                "note": "未进行人工逐张审核; 不以模型或搜索冒充人工审核",
            },
            "cases": pork_results,
        },
        "human_correction": {
            "status": "not_claimed",
            "reviewed_cases": 0,
            "total_cases": len(weighed_results),
            "human_correction_rate": None,
            "note": (
                "G29 使用公开数据自带称重真值做外部评测, 未进行人工逐张审核, "
                "不计算人工修正率; G26/G28 的人工审核仍为 pending"
            ),
        },
        "cases": weighed_results,
        "invariants": invariants,
        "comparison_note": (
            "G29 是独立外部补充评测, 不修改 G26/G28 报告. Nutrition5k 单食材餐盘为"
            "俯视固定机位且菜式偏西式, 与 G26/G28 生活照片及企业库存拍照存在域差异; "
            "数量指标仅在预测命中预期 food_id 时计算 MAPE/MAE 并同时报告覆盖率, "
            "不能当作企业现场准确率或人工修正率."
        ),
        "caveats": [
            "G29 外部称重子集来自 Nutrition5k CC BY 4.0 公开数据, 20 张单食材餐盘覆盖 10 类 catalog 食材, 非 G26/G28 的 100 张照片.",
            "Nutrition5k 是 Google 食堂俯视餐盘数据, 域差异明显; MAPE 仅在预测命中同一 food_id 的样本上计算, 未命中样本通过 coverage_rate/unmatched_cases 明示, 不作企业现场结论.",
            "pork_loin 仅补充 2 张 Wikimedia Commons 生猪肉里脊公开真图, 无称重克重真值, 不计数量 MAPE.",
            "公开食堂采购/带量菜单只能作为公共食堂参考, 无法替代真实企业历史消耗与现场降本实验; 人工逐张审核仍待真实 reviewer.",
            "图片仅缓存在本地 gitignored 目录 eval/cache/g29_external, 仓库只提交来源清单/指纹/预测与汇总证据.",
        ],
    }


def _write_predictions_csv(path: Path, results: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(PREDICTION_FIELDS))
        writer.writeheader()
        for result in results:
            expected_items = result["expected_items"]
            expected_grams = expected_items[0]["grams"] if expected_items else None
            predicted_by_id = {
                item["food_id"]: item for item in result["predicted_items"]
            }
            first_predicted = result["predicted_items"][0] if result[
                "predicted_items"
            ] else None
            matched_predicted = (
                predicted_by_id.get(expected_items[0]["food_id"])
                if expected_items
                else None
            )
            selected_predicted = (
                matched_predicted if matched_predicted is not None else first_predicted
            )
            writer.writerow(
                {
                    "subset": result["subset"],
                    "case_id": result["case_id"],
                    "image_file": result["image_file"],
                    "scene": result["scene"],
                    "status": result["status"],
                    "expected_food_ids": ";".join(
                        item["food_id"] for item in expected_items
                    ),
                    "expected_grams": "" if expected_grams is None else str(expected_grams),
                    "predicted_food_ids": ";".join(
                        item["food_id"] for item in result["predicted_items"]
                    ),
                    "predicted_grams": (
                        ""
                        if selected_predicted is None
                        else str(selected_predicted["grams"])
                    ),
                    "tp": ";".join(result["tp"]),
                    "fp": ";".join(result["fp"]),
                    "fn": ";".join(result["fn"]),
                    "exact_set_match": (
                        "true" if result["exact_set_match"] else "false"
                    ),
                    "expected_items_json": json.dumps(
                        expected_items, ensure_ascii=False, separators=(",", ":")
                    ),
                    "predicted_items_json": json.dumps(
                        result["predicted_items"],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    "unknown_food_ids": ";".join(result["unknown_food_ids"]),
                    "latency_ms": (
                        ""
                        if result["latency_ms"] is None
                        else str(result["latency_ms"])
                    ),
                    "model": result["model"] or "",
                    "provider": result["provider"] or "",
                    "error": result["error"] or "",
                }
            )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_live_client() -> VisionClient:
    settings = Settings.from_env()
    return OpenAICompatibleVisionClient(
        base_url=settings.vision_base_url,
        model=settings.vision_model,
        timeout_s=settings.vision_timeout_s,
        api_key=settings.vision_api_key,
        disable_thinking=settings.vision_disable_thinking,
    )


def run_g29_evaluation(
    *,
    weighed_manifest_path: Path | None = None,
    pork_loin_manifest_path: Path | None = None,
    external_sources_path: Path | None = None,
    images_dir: Path | None = None,
    client: VisionClient | None = None,
    out_dir: Path | None = None,
    catalog: Catalog | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> dict[str, Any]:
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0 and 1")
    weighed_source = (
        weighed_manifest_path
        if weighed_manifest_path is not None
        else WEIGHED_MANIFEST_PATH
    )
    pork_source = (
        pork_loin_manifest_path
        if pork_loin_manifest_path is not None
        else PORK_LOIN_MANIFEST_PATH
    )
    registry_source = (
        external_sources_path
        if external_sources_path is not None
        else EXTERNAL_SOURCES_PATH
    )
    weighed_manifest = load_weighed_manifest(weighed_source)
    pork_manifest = load_pork_loin_manifest(pork_source)
    registry_summary = load_external_registry_summary(registry_source)
    resolved_catalog = (
        catalog if catalog is not None else Catalog.from_dir(default_fixture_dir())
    )
    for case in weighed_manifest.cases:
        if case.expected_food_id not in resolved_catalog.foods:
            raise ValueError(
                f"case {case.id} references unknown catalog food "
                f"{case.expected_food_id!r}"
            )
    for pork_case in pork_manifest.cases:
        if pork_case.expected_food_id not in resolved_catalog.foods:
            raise ValueError(
                f"case {pork_case.id} references unknown catalog food "
                f"{pork_case.expected_food_id!r}"
            )
    resolved_images_dir = images_dir if images_dir is not None else DEFAULT_IMAGES_DIR
    resolved_client = client if client is not None else _build_live_client()
    prompt = build_vision_prompt(resolved_catalog)
    weighed_results: list[dict[str, Any]] = []
    for case in weighed_manifest.cases:
        image_bytes, mime_type = _load_case_image(
            case_id=case.id,
            image_file=case.image_file,
            image_bytes=case.image_bytes,
            image_sha256=case.image_sha256,
            download_url=case.download_url,
            images_dir=resolved_images_dir,
        )
        weighed_results.append(
            _evaluate_case(
                subset="nutrition5k_weighed",
                case_id=case.id,
                image_file=case.image_file,
                scene=case.scene,
                image_sha256=case.image_sha256,
                image_bytes=case.image_bytes,
                expected_food_id=case.expected_food_id,
                expected_grams=case.expected_grams,
                client=resolved_client,
                bytes_payload=image_bytes,
                mime_type=mime_type,
                system=VISION_SYSTEM,
                user=prompt,
                catalog=resolved_catalog,
                confidence_threshold=confidence_threshold,
            )
        )
    pork_results: list[dict[str, Any]] = []
    for pork_case in pork_manifest.cases:
        image_bytes, mime_type = _load_case_image(
            case_id=pork_case.id,
            image_file=pork_case.image_file,
            image_bytes=pork_case.image_bytes,
            image_sha256=pork_case.image_sha256,
            download_url=pork_case.download_url,
            images_dir=resolved_images_dir,
        )
        pork_results.append(
            _evaluate_case(
                subset="pork_loin_public",
                case_id=pork_case.id,
                image_file=pork_case.image_file,
                scene=pork_case.scene,
                image_sha256=pork_case.image_sha256,
                image_bytes=pork_case.image_bytes,
                expected_food_id=pork_case.expected_food_id,
                expected_grams=None,
                client=resolved_client,
                bytes_payload=image_bytes,
                mime_type=mime_type,
                system=VISION_SYSTEM,
                user=prompt,
                catalog=resolved_catalog,
                confidence_threshold=confidence_threshold,
            )
        )
    summary = build_summary(
        weighed_manifest,
        weighed_results,
        pork_manifest,
        pork_results,
        registry_summary=registry_summary,
        provider=getattr(resolved_client, "provider", "unknown"),
        model=getattr(resolved_client, "model", "unknown"),
        confidence_threshold=confidence_threshold,
    )
    if out_dir is None:
        return summary

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    predictions_path = out_dir / "predictions.csv"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    all_results = weighed_results + pork_results
    _write_predictions_csv(predictions_path, all_results)
    image_inputs: dict[str, dict[str, Any]] = {}
    for weighed_case in weighed_manifest.cases:
        image_inputs[f"images/{weighed_case.image_file}"] = {
            "sha256": weighed_case.image_sha256,
            "bytes": weighed_case.image_bytes,
        }
    for pork_case in pork_manifest.cases:
        image_inputs[f"images/{pork_case.image_file}"] = {
            "sha256": pork_case.image_sha256,
            "bytes": pork_case.image_bytes,
        }
    manifest_record = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": (
            "python -m shiheng.evaluation.g29_external_supplement_eval "
            f"--weighed-manifest {weighed_source.as_posix()} "
            f"--pork-loin-manifest {pork_source.as_posix()} "
            f"--external-sources {registry_source.as_posix()} "
            f"--images-dir {resolved_images_dir.as_posix()} "
            f"--out-dir {out_dir.as_posix()}"
        ),
        "client": {
            "provider": summary["model"]["provider"],
            "model": summary["model"]["model"],
            "confidence_threshold": confidence_threshold,
        },
        "inputs": {
            weighed_source.name: {
                "sha256": _sha256(weighed_source),
                "bytes": weighed_source.stat().st_size,
            },
            pork_source.name: {
                "sha256": _sha256(pork_source),
                "bytes": pork_source.stat().st_size,
            },
            registry_source.name: {
                "sha256": _sha256(registry_source),
                "bytes": registry_source.stat().st_size,
            },
            **image_inputs,
        },
        "files": {
            summary_path.name: {
                "sha256": _sha256(summary_path),
                "bytes": summary_path.stat().st_size,
            },
            predictions_path.name: {
                "sha256": _sha256(predictions_path),
                "bytes": predictions_path.stat().st_size,
            },
        },
        "notes": [
            "Independent G29 external supplement; G26/G28 reports remain unchanged.",
            "Nutrition5k measured subset: 20 single-ingredient overhead dishes across 10 catalog foods with public dish metadata grams.",
            "Wikimedia Commons pork_loin supplement: 2 raw pork tenderloin photos with source page, author, license and retrieval note.",
            "Single NVIDIA free API call per image with production prompt/parser; no retries.",
            "Images live only in gitignored eval/cache/g29_external; summary.json and predictions.csv are evidence.",
        ],
    }
    manifest_path_out = out_dir / "manifest.json"
    manifest_path_out.write_text(
        json.dumps(manifest_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weighed-manifest", type=Path, default=WEIGHED_MANIFEST_PATH)
    parser.add_argument(
        "--pork-loin-manifest", type=Path, default=PORK_LOIN_MANIFEST_PATH
    )
    parser.add_argument(
        "--external-sources", type=Path, default=EXTERNAL_SOURCES_PATH
    )
    parser.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
    )
    args = parser.parse_args(argv)
    summary = run_g29_evaluation(
        weighed_manifest_path=args.weighed_manifest,
        pork_loin_manifest_path=args.pork_loin_manifest,
        external_sources_path=args.external_sources,
        images_dir=args.images_dir,
        out_dir=args.out_dir,
        confidence_threshold=args.confidence_threshold,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "weighed_cases": summary["case_status"]["total_cases"],
                "model": summary["model"]["model"],
                "weighed_micro_f1": summary["food_metrics"]["micro"]["f1"],
                "weighed_macro_f1_expected_foods": summary["food_metrics"][
                    "macro_f1_expected_foods"
                ],
                "quantity_metrics": summary["quantity_metrics"],
                "pork_loin_supplement": {
                    "cases": summary["pork_loin_supplement"]["case_status"][
                        "total_cases"
                    ],
                    "ok_cases": summary["pork_loin_supplement"]["case_status"][
                        "ok_cases"
                    ],
                    "exact_set_match_count": summary["pork_loin_supplement"][
                        "food_metrics"
                    ]["exact_set_match_count"],
                },
                "passed": summary["invariants"]["passed"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary["invariants"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())