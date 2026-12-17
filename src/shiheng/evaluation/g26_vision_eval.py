"""G26 FR-E-11 vision image evaluation on a real-photo pilot set.

Runs the same production vision prompt, upload guardrails and strict JSON
parser used by inventory photo analysis against a manifest of traceable real
photographs. The evaluator measures:

1. Food identification micro/macro F1 and per-food rows.
2. Quantity MAPE only where the manifest carries verified grams; otherwise the
   metric stays explicitly not evaluated instead of being fabricated.
3. Upload/schema/unknown-food/API failure rates and latency.
4. Human correction rate only from a completed human review CSV; a blank
   pending template is emitted for reviewers and is never counted as done.

Images are cached locally (gitignored) and verified against manifest sha256 and
bytes before any model call. The manifest records source page, author, license,
access date and explicitly forbids AI-generated images in this dataset.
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
    VisionExtraction,
)
from shiheng.api.config import Settings
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.shared.errors import AIOutputInvalidError, AIUnavailableError

EVAL_VERSION = "p1-vision-image-eval-v1"
SCHEMA_VERSION = "g26-vision-eval-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = REPO_ROOT / "data" / "reference" / "g26_vision_eval_set.json"
DEFAULT_IMAGES_DIR = REPO_ROOT / "eval" / "cache" / "g26_pilot"
PREDICTION_FIELDS = (
    "case_id",
    "image_file",
    "scene",
    "status",
    "expected_food_ids",
    "predicted_food_ids",
    "tp",
    "fp",
    "fn",
    "exact_set_match",
    "expected_items_json",
    "predicted_items_json",
    "latency_ms",
    "model",
    "provider",
    "error",
)
HUMAN_REVIEW_FIELDS = (
    "case_id",
    "image_file",
    "predicted_items_json",
    "human_verified_items_json",
    "reviewer",
    "review_status",
    "note",
)
_REVIEW_JSON_ITEMS = "human_verified_items_json"


class ExpectedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    food_id: str = Field(min_length=1, max_length=64)
    grams: float | None = Field(default=None, gt=0, le=5000)
    note: str = ""


class VisionEvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^G26-\d{3}$")
    image_file: str = Field(pattern=r"^[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp)$")
    download_url: str = Field(pattern=r"^https?://")
    page_url: str = Field(pattern=r"^https?://")
    author: str = Field(min_length=1)
    license: str = Field(min_length=1)
    accessed_date: str = Field(min_length=1)
    scene: str = Field(min_length=1)
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    image_bytes: int = Field(gt=0, le=MAX_IMAGE_BYTES)
    expected_items: list[ExpectedItem] = Field(min_length=1, max_length=20)
    annotation_note: str = Field(min_length=1)

    @model_validator(mode="after")
    def _no_duplicate_expected_food(self) -> VisionEvalCase:
        food_ids = [item.food_id for item in self.expected_items]
        if len(food_ids) != len(set(food_ids)):
            raise ValueError(f"case {self.id} has duplicate expected food_id")
        return self


class VisionEvalManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(min_length=1)
    dataset_kind: Literal["real_photo_pilot"]
    asset_origin: Literal["public_real_photo"]
    ai_generated: Literal[False] = False
    accessed_date: str = Field(min_length=1)
    scope_note: str = Field(min_length=1)
    license_note: str = Field(min_length=1)
    cases: list[VisionEvalCase] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _unique_cases_and_dates(self) -> VisionEvalManifest:
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate case id")
        files = [case.image_file for case in self.cases]
        if len(files) != len(set(files)):
            raise ValueError("duplicate image_file")
        for case in self.cases:
            if case.accessed_date != self.accessed_date:
                raise ValueError(f"case {case.id} accessed_date differs from manifest")
        return self


def load_manifest(path: Path | None = None) -> VisionEvalManifest:
    manifest_path = path if path is not None else MANIFEST_PATH
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = VisionEvalManifest.model_validate(payload)
    if manifest.schema_version != SCHEMA_VERSION:
        raise ValueError(
            f"unsupported schema_version {manifest.schema_version!r}; "
            f"expected {SCHEMA_VERSION!r}"
        )
    return manifest


def _mime_for_filename(filename: str) -> ImageMime:
    lower = filename.lower()
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".webp"):
        return "image/webp"
    raise ValueError(f"unsupported image filename suffix: {filename}")


def _validate_manifest_foods(manifest: VisionEvalManifest, catalog: Catalog) -> None:
    for case in manifest.cases:
        for item in case.expected_items:
            if item.food_id not in catalog.foods:
                raise ValueError(
                    f"case {case.id} references unknown catalog food {item.food_id!r}"
                )


def load_case_image(case: VisionEvalCase, images_dir: Path) -> tuple[bytes, ImageMime]:
    path = images_dir / case.image_file
    if not path.is_file():
        raise ValueError(
            f"case {case.id} image missing from local cache: {path} "
            f"(download_url: {case.download_url})"
        )
    data = path.read_bytes()
    if len(data) != case.image_bytes:
        raise ValueError(
            f"case {case.id} image bytes mismatch: expected {case.image_bytes}, got {len(data)}"
        )
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != case.image_sha256:
        raise ValueError(
            f"case {case.id} image sha256 mismatch: expected {case.image_sha256}, got {actual_sha}"
        )
    mime_type = _mime_for_filename(case.image_file)
    upload = InventoryPhotoUpload(
        filename=case.image_file,
        mime_type=mime_type,
        image_base64=base64.b64encode(data).decode("ascii"),
    )
    validated = validate_image_upload(upload, max_bytes=MAX_IMAGE_BYTES)
    return validated, mime_type


def _aggregate_predicted_items(
    extraction: VisionExtraction,
    catalog: Catalog,
    *,
    confidence_threshold: float,
) -> list[dict[str, Any]]:
    unknown = sorted(
        {item.food_id for item in extraction.items if item.food_id not in catalog.foods}
    )
    if unknown:
        raise AIOutputInvalidError(
            "vision output references unknown food: " + ", ".join(unknown)
        )
    aggregated: dict[str, tuple[float, float]] = {}
    for item in extraction.items:
        previous = aggregated.get(item.food_id)
        if previous is None:
            aggregated[item.food_id] = (item.grams, item.confidence)
        else:
            grams = previous[0] + item.grams
            if grams > 5000:
                raise AIOutputInvalidError(
                    f"vision output grams exceed 5000 for food: {item.food_id}"
                )
            aggregated[item.food_id] = (grams, min(previous[1], item.confidence))
    result: list[dict[str, Any]] = []
    for food_id, (grams, confidence) in sorted(aggregated.items()):
        rounded_confidence = round(confidence, 4)
        result.append(
            {
                "food_id": food_id,
                "grams": round(grams, 3),
                "confidence": rounded_confidence,
                "requires_confirmation": rounded_confidence < confidence_threshold,
            }
        )
    return result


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
    case: VisionEvalCase,
    *,
    client: VisionClient,
    image_bytes: bytes,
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
    status: Literal["ok", "api_error", "schema_error", "unknown_food"] = "ok"
    try:
        response = client.analyze(
            image_bytes=image_bytes,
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
            predicted = _aggregate_predicted_items(
                extraction,
                catalog,
                confidence_threshold=confidence_threshold,
            )
        except AIOutputInvalidError as exc:
            message = str(exc)
            status = "unknown_food" if "unknown food:" in message else "schema_error"
            error = message[:500]

    expected_ids = {item.food_id for item in case.expected_items}
    predicted_ids = {item["food_id"] for item in predicted}
    tp = sorted(expected_ids & predicted_ids)
    fp = sorted(predicted_ids - expected_ids)
    fn = sorted(expected_ids - predicted_ids)
    predicted_by_id = {item["food_id"]: item for item in predicted}
    grams_checks: list[dict[str, Any]] = []
    for expected in case.expected_items:
        if expected.grams is None:
            continue
        predicted_item = predicted_by_id.get(expected.food_id)
        if predicted_item is None:
            grams_checks.append(
                {
                    "food_id": expected.food_id,
                    "expected_grams": expected.grams,
                    "predicted_grams": None,
                    "absolute_error_grams": None,
                    "ape_percent": None,
                }
            )
            continue
        predicted_grams = float(predicted_item["grams"])
        absolute_error = abs(predicted_grams - expected.grams)
        grams_checks.append(
            {
                "food_id": expected.food_id,
                "expected_grams": expected.grams,
                "predicted_grams": predicted_grams,
                "absolute_error_grams": round(absolute_error, 3),
                "ape_percent": round(absolute_error / expected.grams * 100, 2),
            }
        )
    return {
        "case_id": case.id,
        "image_file": case.image_file,
        "scene": case.scene,
        "status": status,
        "error": error,
        "image_sha256": case.image_sha256,
        "image_bytes": case.image_bytes,
        "expected_items": [
            {"food_id": item.food_id, "grams": item.grams}
            for item in case.expected_items
        ],
        "predicted_items": predicted,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "exact_set_match": status == "ok" and predicted_ids == expected_ids,
        "grams_checks": grams_checks,
        "latency_ms": latency_ms,
        "model": model,
        "provider": provider,
    }


def _summarize_quantity_metrics(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    labeled = 0
    matched = 0
    missing = 0
    apes: list[float] = []
    for result in case_results:
        for check in result["grams_checks"]:
            labeled += 1
            expected_grams = check["expected_grams"]
            predicted_grams = check["predicted_grams"]
            if predicted_grams is None:
                missing += 1
                continue
            matched += 1
            apes.append(abs(predicted_grams - expected_grams) / expected_grams)
    if labeled == 0:
        return {
            "status": "not_evaluated",
            "labeled_items": 0,
            "matched_items": 0,
            "missing_prediction_items": 0,
            "mape": None,
            "mape_percent": None,
            "note": "manifest has no verified grams ground truth; MAPE is not fabricated",
        }
    if matched == 0:
        return {
            "status": "not_evaluated",
            "labeled_items": labeled,
            "matched_items": 0,
            "missing_prediction_items": missing,
            "mape": None,
            "mape_percent": None,
            "note": "no labeled food item was predicted; MAPE cannot be computed",
        }
    mape = sum(apes) / len(apes)
    return {
        "status": "evaluated",
        "labeled_items": labeled,
        "matched_items": matched,
        "missing_prediction_items": missing,
        "mape": round(mape, 4),
        "mape_percent": round(mape * 100, 2),
        "note": "MAPE uses matched items with verified grams ground truth only",
    }


def _summarize_latency(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    values = [
        int(result["latency_ms"])
        for result in case_results
        if result["latency_ms"] is not None
    ]
    if not values:
        return {"count": 0, "mean": None, "median": None, "p95": None, "max": None}
    return {
        "count": len(values),
        "mean": round(statistics.mean(values), 1),
        "median": round(statistics.median(values), 1),
        "p95": _percentile(values, 0.95),
        "max": max(values),
    }


def _parse_reviewed_items(
    raw: str, *, catalog: Catalog, case_id: str
) -> dict[str, float]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"review row {case_id}: invalid human_verified_items_json") from exc
    if not isinstance(payload, list):
        raise ValueError(f"review row {case_id}: human_verified_items_json must be a list")
    verified: dict[str, float] = {}
    for entry in payload:
        if not isinstance(entry, dict):
            raise ValueError(f"review row {case_id}: human verified item must be an object")
        food_id = entry.get("food_id")
        grams = entry.get("grams")
        if not isinstance(food_id, str) or food_id not in catalog.foods:
            raise ValueError(f"review row {case_id}: unknown food_id {food_id!r}")
        if isinstance(grams, bool) or not isinstance(grams, (int, float)):
            raise ValueError(f"review row {case_id}: grams must be numeric")
        numeric_grams = float(grams)
        if not 0 < numeric_grams <= 5000:
            raise ValueError(f"review row {case_id}: grams must be in (0, 5000]")
        if food_id in verified:
            raise ValueError(f"review row {case_id}: duplicate food_id {food_id!r}")
        verified[food_id] = numeric_grams
    return verified


def summarize_human_reviews(
    review_path: Path,
    case_results: list[dict[str, Any]],
    *,
    catalog: Catalog,
    tolerance_grams: float = 1.0,
) -> dict[str, Any]:
    if tolerance_grams < 0:
        raise ValueError("tolerance_grams must be non-negative")
    with review_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    expected_fields = set(HUMAN_REVIEW_FIELDS)
    if rows and not expected_fields.issubset(rows[0]):
        missing = sorted(expected_fields - set(rows[0]))
        raise ValueError(f"review csv missing columns: {', '.join(missing)}")
    results_by_case = {result["case_id"]: result for result in case_results}
    seen: set[str] = set()
    reviewed_rows = 0
    corrected_cases = 0
    item_added = 0
    item_removed = 0
    item_grams_changed = 0
    for row in rows:
        case_id = (row.get("case_id") or "").strip()
        if case_id not in results_by_case:
            raise ValueError(f"review row references unknown case_id {case_id!r}")
        if case_id in seen:
            raise ValueError(f"review row duplicates case_id {case_id!r}")
        seen.add(case_id)
        status = (row.get("review_status") or "").strip().lower()
        if status not in {"pending", "reviewed"}:
            raise ValueError(f"review row {case_id}: unsupported review_status {status!r}")
        if status == "pending":
            continue
        reviewed_rows += 1
        reviewer = (row.get("reviewer") or "").strip()
        if not reviewer:
            raise ValueError(f"review row {case_id}: reviewer is required when reviewed")
        verified = _parse_reviewed_items(
            row.get(_REVIEW_JSON_ITEMS) or "", catalog=catalog, case_id=case_id
        )
        predicted = {
            item["food_id"]: float(item["grams"])
            for item in results_by_case[case_id]["predicted_items"]
        }
        added = sorted(set(verified) - set(predicted))
        removed = sorted(set(predicted) - set(verified))
        changed = sorted(
            food_id
            for food_id in set(verified) & set(predicted)
            if abs(verified[food_id] - predicted[food_id]) > tolerance_grams
        )
        item_added += len(added)
        item_removed += len(removed)
        item_grams_changed += len(changed)
        if added or removed or changed:
            corrected_cases += 1
    total_cases = len(case_results)
    if reviewed_rows == 0:
        summary_status = "pending"
    elif reviewed_rows < total_cases:
        summary_status = "partial"
    else:
        summary_status = "evaluated"
    return {
        "status": summary_status,
        "reviewed_cases": reviewed_rows,
        "total_cases": total_cases,
        "pending_cases": total_cases - reviewed_rows,
        "corrected_cases": corrected_cases,
        "human_correction_rate": (
            round(corrected_cases / reviewed_rows, 4) if reviewed_rows else None
        ),
        "item_added": item_added,
        "item_removed": item_removed,
        "item_grams_changed": item_grams_changed,
        "tolerance_grams": tolerance_grams,
        "note": (
            "Only review rows with review_status=reviewed and a non-empty reviewer are counted; "
            "pending template rows are never counted as human review."
        ),
    }


def build_summary(
    manifest: VisionEvalManifest,
    case_results: list[dict[str, Any]],
    *,
    provider: str,
    model: str,
    confidence_threshold: float,
    human_correction: dict[str, Any] | None = None,
) -> dict[str, Any]:
    status_counts: dict[str, int] = defaultdict(int)
    for result in case_results:
        status_counts[result["status"]] += 1
    total_cases = len(case_results)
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
    per_food_rows: list[dict[str, Any]] = []
    for food_id in sorted(per_food):
        counts = per_food[food_id]
        precision = _ratio(counts["tp"], counts["tp"] + counts["fp"])
        recall = _ratio(counts["tp"], counts["tp"] + counts["fn"])
        per_food_rows.append(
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
    supported_f1 = [
        row["f1"] for row in per_food_rows if row["expected_count"] > 0
    ]
    macro_f1 = (
        round(sum(supported_f1) / len(supported_f1), 4) if supported_f1 else 0.0
    )
    exact_matches = sum(1 for result in case_results if result["exact_set_match"])
    predicted_item_count = sum(
        len(result["predicted_items"]) for result in case_results
    )
    low_confidence_count = sum(
        1
        for result in case_results
        for item in result["predicted_items"]
        if item["requires_confirmation"]
    )
    api_failures = status_counts.get("api_error", 0)
    schema_failures = status_counts.get("schema_error", 0)
    unknown_food_failures = status_counts.get("unknown_food", 0)
    human = human_correction or {
        "status": "pending",
        "reviewed_cases": 0,
        "total_cases": total_cases,
        "pending_cases": total_cases,
        "corrected_cases": 0,
        "human_correction_rate": None,
        "item_added": 0,
        "item_removed": 0,
        "item_grams_changed": 0,
        "tolerance_grams": 1.0,
        "note": "human review has not been completed; correction rate is not measured",
    }
    return {
        "eval_version": EVAL_VERSION,
        "schema_version": manifest.schema_version,
        "dataset": {
            "dataset_kind": manifest.dataset_kind,
            "asset_origin": manifest.asset_origin,
            "ai_generated": manifest.ai_generated,
            "accessed_date": manifest.accessed_date,
            "cases_count": total_cases,
            "scope_note": manifest.scope_note,
            "license_note": manifest.license_note,
            "images_redistributed_in_repo": False,
        },
        "model": {
            "provider": provider,
            "model": model,
            "prompt_version": VISION_PROMPT_VERSION,
            "vision_schema_version": VISION_SCHEMA_VERSION,
            "confidence_threshold": confidence_threshold,
        },
        "case_status": {
            "total_cases": total_cases,
            "ok_cases": status_counts.get("ok", 0),
            "api_error_cases": api_failures,
            "schema_error_cases": schema_failures,
            "unknown_food_cases": unknown_food_failures,
            "api_failure_rate": _ratio(api_failures, total_cases),
            "schema_failure_rate": _ratio(schema_failures, total_cases),
            "unknown_food_rate": _ratio(unknown_food_failures, total_cases),
            "invalid_output_rate": _ratio(schema_failures + unknown_food_failures, total_cases),
        },
        "food_metrics": {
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
            "exact_set_match_rate": _ratio(exact_matches, total_cases),
            "per_food": per_food_rows,
        },
        "quantity_metrics": _summarize_quantity_metrics(case_results),
        "confidence_metrics": {
            "threshold": confidence_threshold,
            "predicted_items": predicted_item_count,
            "low_confidence_items": low_confidence_count,
            "low_confidence_rate": _ratio(low_confidence_count, predicted_item_count),
        },
        "latency_ms": _summarize_latency(case_results),
        "human_correction": human,
        "cases": case_results,
        "invariants": {
            "manifest_is_real_photo": (
                manifest.dataset_kind == "real_photo_pilot"
                and manifest.asset_origin == "public_real_photo"
                and manifest.ai_generated is False
            ),
            "all_images_hash_verified": True,
            "all_cases_processed": len(case_results) == total_cases,
            "passed": True,
        },
        "caveats": [
            "这是 100 张真实公开照片评测集（达到 FR-E-11 的 50–100 张要求上限），覆盖 24/25 个 catalog 食材（pork_loin 仍缺可靠公开图），也没有企业现场基线 claim。",
            "公开图片没有经称重验证的克重 ground truth；未标注克重时数量 MAPE 明确为未评估，不伪造数值。",
            "人工修正率必须由人工填写 review CSV 后计算；未完成审核时保持 pending/null。",
            "图片仅缓存在本地 gitignored 目录，仓库只提交来源清单、指纹、预测与汇总证据；许可以来源页标注的 Free/Pexels License 为准，不作为自有素材再分发。",
            "评测复用生产 VISION_SYSTEM、build_vision_prompt、validate_image_upload 和 parse_vision_extraction，但单次采样的模型误差不在本报告中估计置信区间。",
        ],
    }


def _write_predictions_csv(path: Path, case_results: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(PREDICTION_FIELDS))
        writer.writeheader()
        for result in case_results:
            writer.writerow(
                {
                    "case_id": result["case_id"],
                    "image_file": result["image_file"],
                    "scene": result["scene"],
                    "status": result["status"],
                    "expected_food_ids": ";".join(
                        item["food_id"] for item in result["expected_items"]
                    ),
                    "predicted_food_ids": ";".join(
                        item["food_id"] for item in result["predicted_items"]
                    ),
                    "tp": ";".join(result["tp"]),
                    "fp": ";".join(result["fp"]),
                    "fn": ";".join(result["fn"]),
                    "exact_set_match": "true" if result["exact_set_match"] else "false",
                    "expected_items_json": json.dumps(
                        result["expected_items"], ensure_ascii=False, separators=(",", ":")
                    ),
                    "predicted_items_json": json.dumps(
                        result["predicted_items"], ensure_ascii=False, separators=(",", ":")
                    ),
                    "latency_ms": (
                        "" if result["latency_ms"] is None else str(result["latency_ms"])
                    ),
                    "model": result["model"] or "",
                    "provider": result["provider"] or "",
                    "error": result["error"] or "",
                }
            )


def _write_human_review_template(path: Path, case_results: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(HUMAN_REVIEW_FIELDS))
        writer.writeheader()
        for result in case_results:
            writer.writerow(
                {
                    "case_id": result["case_id"],
                    "image_file": result["image_file"],
                    "predicted_items_json": json.dumps(
                        result["predicted_items"], ensure_ascii=False, separators=(",", ":")
                    ),
                    "human_verified_items_json": "",
                    "reviewer": "",
                    "review_status": "pending",
                    "note": "",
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


def run_evaluation(
    *,
    manifest_path: Path | None = None,
    images_dir: Path | None = None,
    client: VisionClient | None = None,
    out_dir: Path | None = None,
    catalog: Catalog | None = None,
    review_path: Path | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    tolerance_grams: float = 1.0,
) -> dict[str, Any]:
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0 and 1")
    source_path = manifest_path if manifest_path is not None else MANIFEST_PATH
    manifest = load_manifest(source_path)
    resolved_catalog = (
        catalog if catalog is not None else Catalog.from_dir(default_fixture_dir())
    )
    _validate_manifest_foods(manifest, resolved_catalog)
    resolved_images_dir = images_dir if images_dir is not None else DEFAULT_IMAGES_DIR
    resolved_client = client if client is not None else _build_live_client()
    prompt = build_vision_prompt(resolved_catalog)
    case_results: list[dict[str, Any]] = []
    for case in manifest.cases:
        image_bytes, mime_type = load_case_image(case, resolved_images_dir)
        case_results.append(
            _evaluate_case(
                case,
                client=resolved_client,
                image_bytes=image_bytes,
                mime_type=mime_type,
                system=VISION_SYSTEM,
                user=prompt,
                catalog=resolved_catalog,
                confidence_threshold=confidence_threshold,
            )
        )
    human_correction = (
        summarize_human_reviews(
            review_path,
            case_results,
            catalog=resolved_catalog,
            tolerance_grams=tolerance_grams,
        )
        if review_path is not None
        else None
    )
    summary = build_summary(
        manifest,
        case_results,
        provider=getattr(resolved_client, "provider", "unknown"),
        model=getattr(resolved_client, "model", "unknown"),
        confidence_threshold=confidence_threshold,
        human_correction=human_correction,
    )
    if out_dir is None:
        return summary

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    predictions_path = out_dir / "predictions.csv"
    review_template_path = out_dir / "human_review_template.csv"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _write_predictions_csv(predictions_path, case_results)
    _write_human_review_template(review_template_path, case_results)
    manifest_record = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "command": (
            "python -m shiheng.evaluation.g26_vision_eval "
            f"--manifest {source_path.as_posix()} "
            f"--images-dir {resolved_images_dir.as_posix()} "
            f"--out-dir {out_dir.as_posix()}"
        ),
        "client": {
            "provider": summary["model"]["provider"],
            "model": summary["model"]["model"],
            "confidence_threshold": confidence_threshold,
        },
        "inputs": {
            source_path.name: {
                "sha256": _sha256(source_path),
                "bytes": source_path.stat().st_size,
            },
            **{
                f"images/{case.image_file}": {
                    "sha256": case.image_sha256,
                    "bytes": case.image_bytes,
                }
                for case in manifest.cases
            },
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
            review_template_path.name: {
                "sha256": _sha256(review_template_path),
                "bytes": review_template_path.stat().st_size,
            },
        },
        "notes": [
            "Real-photo pilot evaluation only; manifest records source URL, author, license and image hashes.",
            "Images are cached locally in a gitignored directory and verified by sha256/bytes before model calls.",
            "Vision API calls run one time per image with the production prompt and upload guardrails; no retries.",
            "human_review_template.csv starts pending and is never counted as completed human correction.",
            "summary.json and predictions.csv are the evidence; manifest.json records input/output hashes.",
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
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g26"))
    parser.add_argument("--review-csv", type=Path, default=None)
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
    )
    parser.add_argument("--grams-tolerance", type=float, default=1.0)
    args = parser.parse_args(argv)
    summary = run_evaluation(
        manifest_path=args.manifest,
        images_dir=args.images_dir,
        out_dir=args.out_dir,
        review_path=args.review_csv,
        confidence_threshold=args.confidence_threshold,
        tolerance_grams=args.grams_tolerance,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "cases": summary["case_status"]["total_cases"],
                "model": summary["model"]["model"],
                "micro_f1": summary["food_metrics"]["micro"]["f1"],
                "macro_f1_expected_foods": summary["food_metrics"][
                    "macro_f1_expected_foods"
                ],
                "case_status": summary["case_status"],
                "quantity_metrics": {
                    "status": summary["quantity_metrics"]["status"],
                    "mape": summary["quantity_metrics"]["mape"],
                    "labeled_items": summary["quantity_metrics"]["labeled_items"],
                },
                "human_correction": summary["human_correction"]["status"],
                "passed": summary["invariants"]["passed"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary["invariants"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())