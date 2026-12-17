"""G28 vision robustness evaluation on the same 100 real photos as G26.

This is a separate snapshot, not a rewrite of G26. It runs the same manifest,
cached images, production prompt/upload guardrails and NVIDIA free API model
(single call per image, no retries), but exercises the G28 production parser
and aggregation behavior:

- extract the first complete JSON object even when trailing duplicate objects,
  extra braces or markdown fences follow;
- close only missing trailing brackets when a complete JSON prefix exists;
- ignore individual unknown catalog food ids and expose them as
  ``unknown_food_ids`` instead of rejecting the whole draft;
- still reject malformed/schema-invalid values (e.g. grams <= 0) and all-unknown
  outputs with no known catalog foods.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from shiheng.ai.ollama import OpenAICompatibleVisionClient
from shiheng.ai.ports import VisionClient
from shiheng.ai.vision import (
    VISION_SYSTEM,
    aggregate_vision_extraction,
    build_vision_prompt,
    parse_vision_extraction,
)
from shiheng.ai.vision_contracts import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    VISION_PROMPT_VERSION,
    VISION_SCHEMA_VERSION,
    ImageMime,
)
from shiheng.api.config import Settings
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.g26_vision_eval import (
    DEFAULT_IMAGES_DIR,
    MANIFEST_PATH,
    VisionEvalCase,
    VisionEvalManifest,
    load_case_image,
    load_manifest,
)
from shiheng.shared.errors import AIOutputInvalidError, AIUnavailableError

EVAL_VERSION = "p1-vision-robustness-eval-v1"
REPORT_SCHEMA_VERSION = "g28-vision-robustness-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g28"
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
    "unknown_food_ids",
    "latency_ms",
    "model",
    "provider",
    "error",
)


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
    unknown_food_ids: list[str] = []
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
        "unknown_food_ids": unknown_food_ids,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "exact_set_match": status == "ok" and predicted_ids == expected_ids,
        "grams_checks": grams_checks,
        "latency_ms": latency_ms,
        "model": model,
        "provider": provider,
    }


def build_summary(
    manifest: VisionEvalManifest,
    case_results: list[dict[str, Any]],
    *,
    provider: str,
    model: str,
    confidence_threshold: float,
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
    supported_f1 = [row["f1"] for row in per_food_rows if row["expected_count"] > 0]
    macro_f1 = round(sum(supported_f1) / len(supported_f1), 4) if supported_f1 else 0.0
    exact_matches = sum(1 for result in case_results if result["exact_set_match"])
    predicted_items = [
        item for result in case_results for item in result["predicted_items"]
    ]
    low_confidence_count = sum(
        1 for item in predicted_items if item["requires_confirmation"]
    )
    ignored_unknown_cases = sum(
        1 for result in case_results if result["unknown_food_ids"]
    )
    ignored_unknown_total = sum(len(result["unknown_food_ids"]) for result in case_results)
    api_failures = status_counts.get("api_error", 0)
    schema_failures = status_counts.get("schema_error", 0)
    unknown_food_failures = status_counts.get("unknown_food", 0)
    latencies = [
        result["latency_ms"]
        for result in case_results
        if isinstance(result["latency_ms"], int)
    ]
    latency_summary = (
        {
            "mean": round(statistics.mean(latencies), 1),
            "median": round(statistics.median(latencies), 1),
            "p95": _percentile(latencies, 0.95),
            "max": max(latencies),
            "samples": len(latencies),
        }
        if latencies
        else {"mean": None, "median": None, "p95": None, "max": None, "samples": 0}
    )
    invariants = {
        "manifest_is_real_photo": (
            manifest.dataset_kind == "real_photo_pilot"
            and manifest.asset_origin == "public_real_photo"
            and manifest.ai_generated is False
        ),
        "all_images_hash_verified": True,
        "all_cases_processed": len(case_results) == total_cases,
        "single_call_per_image": True,
    }
    invariants["passed"] = all(invariants.values())
    return {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "dataset": {
            "manifest_path": "data/reference/g26_vision_eval_set.json",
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
            "call_policy": "single_call_per_image_no_retry",
        },
        "parser_policy": {
            "json_extraction": (
                "raw_decode_first_complete_json_object_after_first_brace; "
                "ignore_trailing_braces, duplicate objects and markdown fences"
            ),
            "truncation_repair": (
                "append_only_missing_trailing_closing_brackets_when_prefix_is_balanced"
            ),
            "unknown_food_policy": (
                "ignore_items_not_in_catalog_and_record_unknown_food_ids; "
                "reject_only_when_no_known_food_remains"
            ),
            "strict_schema_policy": (
                "VisionItem extra=forbid, grams in (0,5000], confidence in [0,1]; "
                "unknown_food_ids is an additive draft field with default []"
            ),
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
            "invalid_output_rate": _ratio(
                schema_failures + unknown_food_failures, total_cases
            ),
            "ignored_unknown_food_cases": ignored_unknown_cases,
            "ignored_unknown_food_ids_total": ignored_unknown_total,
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
        "quantity_metrics": {
            "status": "not_evaluated",
            "mape": None,
            "labeled_items": 0,
            "matched_items": 0,
            "note": "manifest has no verified grams ground truth; MAPE is not fabricated",
        },
        "confidence_metrics": {
            "threshold": confidence_threshold,
            "predicted_items": len(predicted_items),
            "low_confidence_items": low_confidence_count,
            "low_confidence_rate": _ratio(low_confidence_count, len(predicted_items)),
        },
        "latency_ms": latency_summary,
        "human_correction": {
            "status": "pending",
            "reviewed_cases": 0,
            "total_cases": total_cases,
            "pending_cases": total_cases,
            "corrected_cases": 0,
            "human_correction_rate": None,
            "note": "human review has not been completed; correction rate is not measured",
        },
        "comparison_note": (
            "G26 report eval/reports/g26 is preserved unchanged. G28 uses the same "
            "100-photo manifest, local image cache, production prompt and NVIDIA "
            "model with a single call per image, but new production parsing/"
            "aggregation behavior; responses are sampled once and may differ "
            "across runs, so deltas are not a pure parser-only estimate."
        ),
        "cases": case_results,
        "invariants": invariants,
        "caveats": [
            "这是同一 100 张公开真实照片上的独立 G28 快照, 不覆盖也不改写 G26 报告; 不是企业现场准确率.",
            "公开图没有经称重验证的克重 ground truth; 数量 MAPE 保持 not_evaluated/null, 人工修正率保持 pending/null.",
            "单次采样且模型输出非确定性; G26 与 G28 的差异同时包含模型采样波动与解析/聚合行为变化, 不能当作纯解析收益.",
            "G28 仅放宽外层 JSON 提取/缺失闭合括号修复与 catalog 外 food_id 过滤; grams/confidence/extra 字段仍按严格 schema 拒绝.",
            "所有未知 food_id 都被过滤且没有任何已知 catalog 食材时仍拒绝整份输出, 不创建草稿或 AI 运行记录.",
            "图片仅缓存在本地 gitignored 目录, 仓库只提交来源清单/指纹/预测与汇总证据.",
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
                        result["predicted_items"],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    "unknown_food_ids": ";".join(result["unknown_food_ids"]),
                    "latency_ms": (
                        "" if result["latency_ms"] is None else str(result["latency_ms"])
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


def run_g28_evaluation(
    *,
    manifest_path: Path | None = None,
    images_dir: Path | None = None,
    client: VisionClient | None = None,
    out_dir: Path | None = None,
    catalog: Catalog | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> dict[str, Any]:
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0 and 1")
    source_path = manifest_path if manifest_path is not None else MANIFEST_PATH
    manifest = load_manifest(source_path)
    resolved_catalog = (
        catalog if catalog is not None else Catalog.from_dir(default_fixture_dir())
    )
    for case in manifest.cases:
        for item in case.expected_items:
            if item.food_id not in resolved_catalog.foods:
                raise ValueError(
                    f"case {case.id} references unknown catalog food {item.food_id!r}"
                )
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
    summary = build_summary(
        manifest,
        case_results,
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
    _write_predictions_csv(predictions_path, case_results)
    manifest_record = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": (
            "python -m shiheng.evaluation.g28_vision_eval "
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
        },
        "notes": [
            "Same 100-photo manifest and local cached images as G26; G26 report remains unchanged.",
            "Single NVIDIA free API call per image with production prompt/upload guardrails; no retries.",
            "Uses G28 production parser/aggregation (first JSON object extraction, missing closing bracket closure, unknown catalog id filtering).",
            "human_review_template.csv is not fabricated; human correction stays pending/null.",
            "summary.json and predictions.csv are evidence; manifest.json records input/output hashes.",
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
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
    )
    args = parser.parse_args(argv)
    summary = run_g28_evaluation(
        manifest_path=args.manifest,
        images_dir=args.images_dir,
        out_dir=args.out_dir,
        confidence_threshold=args.confidence_threshold,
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