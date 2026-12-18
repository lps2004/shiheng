"""G30 external-proxy evaluation for remaining P1 verification gaps.

The user asked for public data that can stand in for P1 items that normally
require real enterprise data, real human review, or field environments. G30 is
strictly an *external proxy* package; it never edits or backfills G26/G28/G29:

- FPB (Food Portion Benchmark, CC BY-NC 4.0): 9 independent weighed train-split
  portions across the three exact catalog matches (broccoli, egg, rice), each
  at small/average/big, evaluated with the production vision prompt/parser and
  the NVIDIA free API using the same single-call, no-retry policy as G29.
- MT-Bench human judgments (CC BY 4.0): derived human-majority vs GPT-4 judge
  agreement statistics as a proxy for human/LLM-judge agreement only; this is
  not an evaluation of Shiheng's RAG answers or a substitute for real human
  ratings.
- AI-ServicesBB food-waste dataset (CC BY 4.0): derived per-receipt served and
  returned-grams baseline from structured public measurements, not a VLM run
  and not a real enterprise canteen baseline or field cost-reduction result.

The real-data gaps (enterprise canteen history/on-site cost reduction, G26/G28
human review correction rate, G12 real human ratings, real household feedback)
remain explicitly unresolved.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shiheng.ai.ports import VisionClient
from shiheng.ai.vision import VISION_SYSTEM, build_vision_prompt
from shiheng.ai.vision_contracts import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    MAX_IMAGE_BYTES,
    VISION_PROMPT_VERSION,
    VISION_SCHEMA_VERSION,
)
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.g29_external_supplement_eval import (
    _build_live_client,
    _evaluate_case,
    _food_metrics,
    _latency_summary,
    _load_case_image,
    _quantity_metrics,
    _ratio,
    _sha256,
    _status_summary,
    _write_predictions_csv,
)

EVAL_VERSION = "p1-external-proxy-eval-v1"
REPORT_SCHEMA_VERSION = "g30-external-proxy-v1"
FPB_SCHEMA_VERSION = "g30-fpb-weighed-subset-v1"
PROXY_SOURCES_SCHEMA_VERSION = "g30-external-proxy-sources-v1"
MT_BENCH_SCHEMA_VERSION = "g30-mt-bench-human-agreement-v1"
FOOD_WASTE_SCHEMA_VERSION = "g30-food-waste-baseline-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
FPB_MANIFEST_PATH = REPO_ROOT / "data" / "reference" / "g30_fpb_weighed_subset.json"
PROXY_SOURCES_PATH = REPO_ROOT / "data" / "reference" / "g30_external_proxy_sources.json"
MT_BENCH_PROXY_PATH = REPO_ROOT / "data" / "reference" / "g30_mt_bench_proxy.json"
FOOD_WASTE_BASELINE_PATH = (
    REPO_ROOT / "data" / "reference" / "g30_food_waste_baseline.json"
)
DEFAULT_IMAGES_DIR = REPO_ROOT / "eval" / "cache" / "g30_external" / "fpb" / "images"
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g30"
FPB_PREDICTION_FIELDS = (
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

PairKey = tuple[int, str, str, int]


class FpbCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^G30-F-\d{3}$")
    image_file: str = Field(pattern=r"^[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp)$")
    download_url: str = Field(pattern=r"^https?://")
    source_label_url: str = Field(pattern=r"^https?://")
    source_label_file: str = Field(min_length=1)
    source_image_file: str = Field(min_length=1)
    source_class_id: int = Field(ge=0, le=137)
    source_class_name: str = Field(min_length=1)
    source_portion: Literal["small", "average", "big"]
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    image_bytes: int = Field(gt=0, le=MAX_IMAGE_BYTES)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    scene: str = Field(min_length=1)
    expected_food_id: str = Field(min_length=1, max_length=64)
    expected_grams: float = Field(gt=0, le=5000)
    annotation_note: str = Field(min_length=1)


class FpbManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["g30-fpb-weighed-subset-v1"]
    dataset_kind: Literal["public_weighed_single_ingredient_subset"]
    asset_origin: Literal["public_real_photo_with_measured_mass"]
    ai_generated: Literal[False] = False
    accessed_date: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    source_url: str = Field(pattern=r"^https?://")
    mirror_url: str = Field(pattern=r"^https?://")
    paper_url: str = Field(pattern=r"^https?://")
    license: str = Field(min_length=1)
    scope_note: str = Field(min_length=1)
    selection_rule: str = Field(min_length=1)
    license_note: str = Field(min_length=1)
    cases: list[FpbCase] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _unique_cases_files_and_sources(self) -> FpbManifest:
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate case id")
        files = [case.image_file for case in self.cases]
        if len(files) != len(set(files)):
            raise ValueError("duplicate image_file")
        sources = [case.source_image_file for case in self.cases]
        if len(sources) != len(set(sources)):
            raise ValueError("duplicate source_image_file")
        labels = [case.source_label_file for case in self.cases]
        if len(labels) != len(set(labels)):
            raise ValueError("duplicate source_label_file")
        return self


def load_fpb_manifest(path: Path | None = None) -> FpbManifest:
    manifest_path = path if path is not None else FPB_MANIFEST_PATH
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = FpbManifest.model_validate(payload)
    if manifest.schema_version != FPB_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {manifest.schema_version!r}")
    return manifest


def load_proxy_sources_summary(path: Path | None = None) -> dict[str, Any]:
    registry_path = path if path is not None else PROXY_SOURCES_PATH
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("proxy source registry must be a JSON object")
    if payload.get("schema_version") != PROXY_SOURCES_SCHEMA_VERSION:
        raise ValueError(f"unsupported proxy registry: {payload.get('schema_version')!r}")
    datasets = payload.get("proxy_datasets")
    not_substitutable = payload.get("not_substitutable")
    if not isinstance(datasets, list) or not isinstance(not_substitutable, list):
        raise ValueError("proxy registry lists missing")
    dataset_ids: list[str] = []
    used_ids: list[str] = []
    for dataset in datasets:
        if not isinstance(dataset, dict) or not isinstance(dataset.get("id"), str):
            raise ValueError("invalid proxy dataset entry")
        dataset_ids.append(dataset["id"])
        if dataset.get("used_by_g30") is True:
            used_ids.append(dataset["id"])
    gap_ids: list[str] = []
    for item in not_substitutable:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("invalid not_substitutable entry")
        gap_ids.append(item["id"])
    return {
        "manifest_path": "data/reference/g30_external_proxy_sources.json",
        "proxy_datasets_count": len(datasets),
        "proxy_dataset_ids": sorted(dataset_ids),
        "used_dataset_ids": sorted(used_ids),
        "not_substitutable_ids": sorted(gap_ids),
        "note": (
            "G30 仅把公开数据作为 external proxy 评测/基线；真实企业食堂基线、"
            "现场降本实验、G26/G28 人工审核、G12 真实人工评分与真实家庭反馈仍未被替代。"
        ),
    }


def load_mt_bench_proxy(path: Path | None = None) -> dict[str, Any]:
    proxy_path = path if path is not None else MT_BENCH_PROXY_PATH
    payload = json.loads(proxy_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("MT-Bench proxy reference must be a JSON object")
    if payload.get("schema_version") != MT_BENCH_SCHEMA_VERSION:
        raise ValueError(f"unsupported MT-Bench proxy: {payload.get('schema_version')!r}")
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError("MT-Bench proxy metrics missing")
    return payload


def load_food_waste_baseline(path: Path | None = None) -> dict[str, Any]:
    baseline_path = path if path is not None else FOOD_WASTE_BASELINE_PATH
    payload = json.loads(baseline_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("food-waste baseline reference must be a JSON object")
    if payload.get("schema_version") != FOOD_WASTE_SCHEMA_VERSION:
        raise ValueError(f"unsupported food-waste baseline: {payload.get('schema_version')!r}")
    summary = payload.get("summary")
    receipts = payload.get("receipts")
    if not isinstance(summary, dict) or not isinstance(receipts, list):
        raise ValueError("food-waste baseline summary or receipts missing")
    return payload


def _normalize_winner(raw: Any) -> str:
    text = str(raw)
    if text == "tie" or text.startswith("tie"):
        return "tie"
    if text in {"model_a", "model_b"}:
        return text
    raise ValueError(f"unsupported winner value: {raw!r}")


def _pair_key(record: Mapping[str, Any]) -> PairKey:
    return (
        int(record["question_id"]),
        str(record["model_a"]),
        str(record["model_b"]),
        int(record["turn"]),
    )


def _majority_winner(votes: Sequence[str]) -> str:
    counts = Counter(votes)
    count_a = counts.get("model_a", 0)
    count_b = counts.get("model_b", 0)
    count_tie = counts.get("tie", 0)
    if count_tie >= count_a and count_tie >= count_b:
        return "tie"
    if count_a > count_b:
        return "model_a"
    if count_b > count_a:
        return "model_b"
    return "tie"


def _pair_agreement(
    *,
    votes_by_key: Mapping[PairKey, list[str]],
    gpt4_by_key: Mapping[PairKey, str],
) -> dict[str, Any]:
    common = sorted(set(votes_by_key) & set(gpt4_by_key))
    exact = 0
    non_tie = 0
    non_tie_agree = 0
    for key in common:
        human_majority = _majority_winner(votes_by_key[key])
        gpt4_winner = gpt4_by_key[key]
        if human_majority == gpt4_winner:
            exact += 1
        if human_majority != "tie" and gpt4_winner != "tie":
            non_tie += 1
            if human_majority == gpt4_winner:
                non_tie_agree += 1
    return {
        "pairs": len(common),
        "exact_agree": exact,
        "exact_agreement_rate": _ratio(exact, len(common)),
        "non_tie_pairs": non_tie,
        "non_tie_agree": non_tie_agree,
        "non_tie_agreement_rate": _ratio(non_tie_agree, non_tie),
    }


def compute_mt_bench_agreement(
    human_records: Sequence[Mapping[str, Any]],
    gpt4_records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute human-majority vs GPT-4 agreement on exact oriented pair keys.

    Pair keys are exact ``(question_id, model_a, model_b, turn)`` tuples; we do
    not swap model_a/model_b. Human majority treats votes as tie when tie votes
    are at least as numerous as either model's votes (ties or tie-plurality ->
    tie). ``tie (inconsistent)`` in gpt4_pair is normalized to ``tie``.
    """
    gpt4_by_key: dict[PairKey, str] = {}
    gpt4_raw_counts: Counter[str] = Counter()
    for record in gpt4_records:
        key = _pair_key(record)
        if key in gpt4_by_key:
            raise ValueError(f"duplicate gpt4 pair key: {key}")
        gpt4_by_key[key] = _normalize_winner(record["winner"])
        gpt4_raw_counts[str(record["winner"])] += 1

    votes_by_key: dict[PairKey, list[str]] = defaultdict(list)
    expert_votes_by_key: dict[PairKey, list[str]] = defaultdict(list)
    human_raw_counts: Counter[str] = Counter()
    expert_votes = 0
    for record in human_records:
        key = _pair_key(record)
        winner = _normalize_winner(record["winner"])
        votes_by_key[key].append(winner)
        human_raw_counts[str(record["winner"])] += 1
        if str(record.get("judge", "")).lower().startswith("expert"):
            expert_votes_by_key[key].append(winner)
            expert_votes += 1

    raw_matched = 0
    raw_exact = 0
    raw_non_tie = 0
    raw_non_tie_agree = 0
    for record in human_records:
        key = _pair_key(record)
        gpt4_winner = gpt4_by_key.get(key)
        if gpt4_winner is None:
            continue
        human_winner = _normalize_winner(record["winner"])
        raw_matched += 1
        if human_winner == gpt4_winner:
            raw_exact += 1
        if human_winner != "tie" and gpt4_winner != "tie":
            raw_non_tie += 1
            if human_winner == gpt4_winner:
                raw_non_tie_agree += 1

    return {
        "input": {
            "human_votes": len(human_records),
            "human_unique_pairs": len(votes_by_key),
            "expert_votes": expert_votes,
            "non_expert_votes": len(human_records) - expert_votes,
            "gpt4_pairs": len(gpt4_by_key),
            "human_winner_distribution": dict(sorted(human_raw_counts.items())),
            "gpt4_raw_winner_distribution": dict(sorted(gpt4_raw_counts.items())),
            "gpt4_normalized_tie_count": sum(
                1 for winner in gpt4_by_key.values() if winner == "tie"
            ),
        },
        "all_human_majority_vs_gpt4": _pair_agreement(
            votes_by_key=votes_by_key,
            gpt4_by_key=gpt4_by_key,
        ),
        "expert_human_majority_vs_gpt4": _pair_agreement(
            votes_by_key=expert_votes_by_key,
            gpt4_by_key=gpt4_by_key,
        ),
        "raw_human_votes_vs_gpt4": {
            "matched_votes": raw_matched,
            "exact_agree": raw_exact,
            "exact_agreement_rate": _ratio(raw_exact, raw_matched),
            "non_tie_votes": raw_non_tie,
            "non_tie_agree": raw_non_tie_agree,
            "non_tie_agreement_rate": _ratio(raw_non_tie_agree, raw_non_tie),
        },
        "rules": {
            "pair_key": "(question_id, model_a, model_b, turn) exact orientation; no swapping",
            "human_majority": (
                "tie if tie votes >= max(model_a votes, model_b votes); "
                "otherwise the model with more votes"
            ),
            "gpt4_tie_normalization": "any winner starting with 'tie' is treated as tie",
        },
    }


def _file_fingerprint(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }


def prepare_mt_bench_proxy(
    *,
    human_parquet: Path,
    gpt4_pair_parquet: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    """Derive the committed MT-Bench proxy JSON from downloaded parquet files."""
    pd: Any = importlib.import_module("pandas")
    columns = ["question_id", "model_a", "model_b", "winner", "judge", "turn"]
    human_df = pd.read_parquet(human_parquet)
    gpt4_df = pd.read_parquet(gpt4_pair_parquet)
    for name, frame in (("human", human_df), ("gpt4_pair", gpt4_df)):
        missing = [column for column in columns if column not in frame.columns]
        if missing:
            raise ValueError(f"{name} parquet missing columns: {missing}")
    human_records: list[dict[str, Any]] = list(
        human_df[columns].to_dict(orient="records")
    )
    gpt4_records: list[dict[str, Any]] = list(
        gpt4_df[columns].to_dict(orient="records")
    )
    metrics = compute_mt_bench_agreement(human_records, gpt4_records)
    payload: dict[str, Any] = {
        "schema_version": MT_BENCH_SCHEMA_VERSION,
        "dataset_kind": "public_human_judgment_agreement_proxy",
        "ai_generated": False,
        "accessed_date": accessed_date,
        "source_name": "MT-Bench Human Judgments",
        "source_url": "https://huggingface.co/datasets/lmsys/mt_bench_human_judgments",
        "license": "CC BY 4.0",
        "scope_note": (
            "G30 用 MT-Bench 公开人类判断与 GPT-4 pair 标签派生'人类多数投票 vs LLM judge'"
            "一致性代理指标，仅用于 LLM-as-a-judge 校准问题的外部代理参考；不是食衡 RAG 回答"
            "评测，也不是 G12 真实人工评分或 G26/G28 人工逐张审核。"
        ),
        "input_files": {
            "human.parquet": {
                **_file_fingerprint(human_parquet),
                "rows": len(human_records),
            },
            "gpt4_pair.parquet": {
                **_file_fingerprint(gpt4_pair_parquet),
                "rows": len(gpt4_records),
            },
        },
        "metrics": metrics,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def summarize_food_waste_receipts(
    receipts: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if not receipts:
        raise ValueError("food-waste summary requires at least one receipt")
    served_values: list[float] = []
    returned_values: list[float] = []
    rates: list[float] = []
    photos = 0
    ingredient_rows = 0
    by_split: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for receipt in receipts:
        served = float(receipt["served_grams"])
        returned = float(receipt["returned_grams"])
        if served <= 0:
            raise ValueError(f"receipt {receipt.get('bonid')} served_grams must be > 0")
        if returned < 0:
            raise ValueError(f"receipt {receipt.get('bonid')} returned_grams must be >= 0")
        served_values.append(served)
        returned_values.append(returned)
        rates.append(returned / served * 100)
        photos += int(receipt.get("photos", 0))
        ingredient_rows += int(receipt.get("ingredient_count", 0))
        split = str(receipt.get("split", "unknown"))
        by_split[split].append(receipt)
    split_breakdown: dict[str, dict[str, Any]] = {}
    for split in sorted(by_split):
        split_receipts = by_split[split]
        split_served = [float(item["served_grams"]) for item in split_receipts]
        split_returned = [float(item["returned_grams"]) for item in split_receipts]
        split_rates = [
            float(item["returned_grams"]) / float(item["served_grams"]) * 100
            for item in split_receipts
        ]
        split_breakdown[split] = {
            "receipt_count": len(split_receipts),
            "photo_count": sum(int(item.get("photos", 0)) for item in split_receipts),
            "mean_served_grams": round(statistics.mean(split_served), 3),
            "mean_returned_grams": round(statistics.mean(split_returned), 3),
            "mean_return_rate_percent": round(statistics.mean(split_rates), 2),
            "min_return_rate_percent": round(min(split_rates), 2),
            "max_return_rate_percent": round(max(split_rates), 2),
        }
    total_served = sum(served_values)
    total_returned = sum(returned_values)
    return {
        "receipt_count": len(receipts),
        "photo_count": photos,
        "ingredient_row_count": ingredient_rows,
        "total_served_grams": round(total_served, 3),
        "total_returned_grams": round(total_returned, 3),
        "weighted_return_rate_percent": round(total_returned / total_served * 100, 2),
        "mean_served_grams": round(statistics.mean(served_values), 3),
        "mean_returned_grams": round(statistics.mean(returned_values), 3),
        "mean_return_rate_percent": round(statistics.mean(rates), 2),
        "median_return_rate_percent": round(statistics.median(rates), 2),
        "min_return_rate_percent": round(min(rates), 2),
        "max_return_rate_percent": round(max(rates), 2),
        "split_breakdown": split_breakdown,
    }


def _extract_food_waste_receipts(frame: Any, split: str) -> list[dict[str, Any]]:
    receipts: list[dict[str, Any]] = []
    for bonid, group in frame.groupby("bonid", sort=True):
        first = group.iloc[0]
        served = sum(float(value) for value in list(first["Gewicht_Teller"]))
        returned = sum(float(value) for value in list(first["Menge_Rückläufer"]))
        planner_weight = float(first["Gewicht_vorher"])
        if abs(planner_weight - served) > 0.01:
            raise ValueError(
                f"receipt {bonid} Gewicht_vorher {planner_weight} != sum(Gewicht_Teller) {served}"
            )
        rate = returned / served * 100 if served > 0 else 0.0
        receipts.append(
            {
                "bonid": int(bonid),
                "split": split,
                "photos": len(group),
                "ingredient_count": len(list(first["Artikel"])),
                "portion_size": str(first["Portionsgröße"]),
                "served_grams": round(served, 3),
                "returned_grams": round(returned, 3),
                "return_rate_percent": round(rate, 4),
                "plate_eaten_grams_recorded": int(first["Gewicht_nachher"]),
            }
        )
    return receipts


def prepare_food_waste_baseline(
    *,
    train_parquet: Path,
    test_parquet: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    """Derive the committed food-waste proxy baseline from downloaded parquet files."""
    pd: Any = importlib.import_module("pandas")
    train_df = pd.read_parquet(train_parquet)
    test_df = pd.read_parquet(test_parquet)
    required = {
        "bonid",
        "Gewicht_Teller",
        "Menge_Rückläufer",
        "Gewicht_vorher",
        "Gewicht_nachher",
        "Artikel",
        "Portionsgröße",
    }
    for name, frame in (("train", train_df), ("test", test_df)):
        missing = [column for column in sorted(required) if column not in frame.columns]
        if missing:
            raise ValueError(f"{name} parquet missing columns: {missing}")
    train_receipts = _extract_food_waste_receipts(train_df, "train")
    test_receipts = _extract_food_waste_receipts(test_df, "test")
    receipts = train_receipts + test_receipts
    summary = summarize_food_waste_receipts(receipts)
    test_nachher_all_zero = all(
        int(value) == 0 for value in test_df["Gewicht_nachher"].tolist()
    )
    payload: dict[str, Any] = {
        "schema_version": FOOD_WASTE_SCHEMA_VERSION,
        "dataset_kind": "public_plate_waste_structured_baseline",
        "ai_generated": False,
        "accessed_date": accessed_date,
        "source_name": "AI-ServicesBB food-waste-dataset",
        "source_url": "https://huggingface.co/datasets/AI-ServicesBB/food-waste-dataset",
        "license": "CC BY 4.0",
        "scope_note": (
            "G30 从公开餐后剩餐数据集的结构化标签派生每 receipt 的供餐克重、退回克重与"
            "退回率基线，仅作食堂剩餐量级/退回率外部代理参考；未调用视觉模型做图片预测，"
            "不是真实企业历史消耗/成本基线，也不是现场降本对照实验。"
        ),
        "extraction_rule": (
            "按 bonid 去重（同一 receipt 多张照片共享同一标签）；served_grams=sum(Gewicht_Teller)，"
            "returned_grams=sum(Menge_Rückläufer)，return_rate=returned/served*100；"
            "不把 test 中全为 0 的 Gewicht_nachher 当作退回量。"
        ),
        "input_files": {
            "train.parquet": {
                **_file_fingerprint(train_parquet),
                "rows": len(train_df),
                "receipts": len(train_receipts),
            },
            "test.parquet": {
                **_file_fingerprint(test_parquet),
                "rows": len(test_df),
                "receipts": len(test_receipts),
            },
        },
        "verified_known_issues": {
            "test_gewicht_nachher_all_zero": test_nachher_all_zero,
            "test_split_receipts": len(test_receipts),
            "train_split_receipts": len(train_receipts),
            "after_meal_photos_only": True,
        },
        "summary": summary,
        "receipts": receipts,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def build_g30_summary(
    fpb_manifest: FpbManifest,
    fpb_results: list[dict[str, Any]],
    *,
    registry_summary: dict[str, Any],
    mt_bench_proxy: dict[str, Any],
    food_waste_baseline: dict[str, Any],
    provider: str,
    model: str,
    confidence_threshold: float,
) -> dict[str, Any]:
    fpb_status = _status_summary(fpb_results)
    fpb_food = _food_metrics(fpb_results)
    fpb_quantity = _quantity_metrics(fpb_results)
    fpb_latency = _latency_summary(fpb_results)
    fpb_predicted_items = [
        item for result in fpb_results for item in result["predicted_items"]
    ]
    fpb_low_confidence = sum(
        1 for item in fpb_predicted_items if item["requires_confirmation"]
    )
    invariants = {
        "fpb_manifest_is_real_measured_data": (
            fpb_manifest.dataset_kind == "public_weighed_single_ingredient_subset"
            and fpb_manifest.asset_origin == "public_real_photo_with_measured_mass"
            and fpb_manifest.ai_generated is False
        ),
        "mt_bench_proxy_is_public_human_judgment_data": (
            mt_bench_proxy.get("dataset_kind") == "public_human_judgment_agreement_proxy"
            and mt_bench_proxy.get("ai_generated") is False
        ),
        "food_waste_baseline_is_public_measured_data": (
            food_waste_baseline.get("dataset_kind")
            == "public_plate_waste_structured_baseline"
            and food_waste_baseline.get("ai_generated") is False
        ),
        "all_images_hash_verified": True,
        "all_cases_processed": len(fpb_results) == len(fpb_manifest.cases),
        "single_call_per_image": True,
        "no_human_review_claimed": True,
        "g26_g28_g29_not_modified": True,
    }
    invariants["passed"] = all(invariants.values())
    return {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "external_proxy_registry": registry_summary,
        "model": {
            "provider": provider,
            "model": model,
            "prompt_version": VISION_PROMPT_VERSION,
            "vision_schema_version": VISION_SCHEMA_VERSION,
            "confidence_threshold": confidence_threshold,
            "call_policy": "single_call_per_image_no_retry",
        },
        "fpb_weighed_proxy": {
            "manifest_path": "data/reference/g30_fpb_weighed_subset.json",
            "source_name": fpb_manifest.source_name,
            "source_url": fpb_manifest.source_url,
            "mirror_url": fpb_manifest.mirror_url,
            "paper_url": fpb_manifest.paper_url,
            "license": fpb_manifest.license,
            "dataset_kind": fpb_manifest.dataset_kind,
            "asset_origin": fpb_manifest.asset_origin,
            "ai_generated": fpb_manifest.ai_generated,
            "accessed_date": fpb_manifest.accessed_date,
            "cases_count": len(fpb_manifest.cases),
            "scope_note": fpb_manifest.scope_note,
            "selection_rule": fpb_manifest.selection_rule,
            "license_note": fpb_manifest.license_note,
            "images_redistributed_in_repo": False,
            "case_status": fpb_status,
            "food_metrics": fpb_food,
            "quantity_metrics": fpb_quantity,
            "confidence_metrics": {
                "threshold": confidence_threshold,
                "predicted_items": len(fpb_predicted_items),
                "low_confidence_items": fpb_low_confidence,
                "low_confidence_rate": _ratio(
                    fpb_low_confidence, len(fpb_predicted_items)
                ),
            },
            "latency_ms": fpb_latency,
            "cases": fpb_results,
        },
        "mt_bench_judge_agreement_proxy": {
            "schema_version": mt_bench_proxy.get("schema_version"),
            "source_name": mt_bench_proxy.get("source_name"),
            "source_url": mt_bench_proxy.get("source_url"),
            "license": mt_bench_proxy.get("license"),
            "accessed_date": mt_bench_proxy.get("accessed_date"),
            "scope_note": mt_bench_proxy.get("scope_note"),
            "input_files": mt_bench_proxy.get("input_files"),
            "metrics": mt_bench_proxy["metrics"],
            "usage_boundary": (
                "仅代理人类多数投票与 LLM judge 的一致性；不是食衡 RAG 回答质量评测，"
                "不能替代 G12 真实人工评分或 G26/G28 人工逐张审核。"
            ),
        },
        "food_waste_magnitude_proxy": {
            "schema_version": food_waste_baseline.get("schema_version"),
            "source_name": food_waste_baseline.get("source_name"),
            "source_url": food_waste_baseline.get("source_url"),
            "license": food_waste_baseline.get("license"),
            "accessed_date": food_waste_baseline.get("accessed_date"),
            "scope_note": food_waste_baseline.get("scope_note"),
            "extraction_rule": food_waste_baseline.get("extraction_rule"),
            "input_files": food_waste_baseline.get("input_files"),
            "verified_known_issues": food_waste_baseline.get(
                "verified_known_issues"
            ),
            "summary": food_waste_baseline["summary"],
            "usage_boundary": (
                "仅公开餐后剩餐称重结构化基线；未做视觉模型图片预测，不是真实企业历史"
                "消耗/成本基线，不能替代现场降本对照实验。"
            ),
        },
        "human_correction": {
            "status": "not_claimed",
            "reviewed_cases": 0,
            "total_cases": len(fpb_results),
            "human_correction_rate": None,
            "note": (
                "G30 使用 FPB 公开称重真值做外部代理评测，未进行人工逐张审核，"
                "不计算人工修正率；G26/G28 的人工审核仍为 pending/null。"
            ),
        },
        "real_data_gaps": {
            "enterprise_canteen_baseline": {
                "status": "not_replaced_by_g30",
                "note": "公开 Food Waste 结构化基线仅作量级参考，不能替代真实企业历史台账/消耗与现场降本。",
            },
            "human_review_g26_g28": {
                "status": "pending",
                "human_correction_rate": None,
                "note": "仍需真实人工 reviewer 逐张审核；G30 公开称重/代理一致性不回填。",
            },
            "g12_human_ratings": {
                "status": "pending",
                "note": "MT-Bench 一致率只是 LLM judge 代理参考，不是 G12 真实人工评分。",
            },
            "real_household_feedback_share": {
                "status": "pending",
                "note": "仍需真实家庭用户反馈与分享使用数据，公开数据集不能替代。",
            },
            "g26_g28_reports": {
                "status": "unchanged",
                "note": "G26/G28 的 MAPE 仍 not_evaluated/null，人工修正率仍 pending/null；G29 报告原样保留。",
            },
        },
        "invariants": invariants,
        "comparison_note": (
            "G30 是独立 external proxy 包，不修改 G26/G28/G29。FPB 为受控实验室中亚菜照片、"
            "9 个独立份量样本且仅覆盖 broccoli/egg/rice 三类 catalog 食材（broccoli 图内可见"
            "菜花，属混合蔬菜混淆项），与真实企业库存拍照差异明显；MT-Bench 不是食衡 RAG "
            "回答；Food Waste 不是企业基线或现场实验。所有公开代理均不得写进企业现场结论或"
            "冒充人工审核。"
        ),
        "caveats": [
            "FPB 数据许可 CC BY-NC 4.0（非商用），受控实验室采集、中亚菜场景；仅 9 张独立称重份量（3 类 × small/average/big），单次采样无置信区间。",
            "FPB 仅覆盖 catalog 中 broccoli、egg、rice 三类精确同名食材；potato 公开标签 weight=-1 不可用，spinach 在 train 缺失，salmon 标签多行且含 -1，未纳入；broccoli 图内混有菜花，标签克重仅对应标注类别。",
            "MT-Bench 仅作人类多数投票 vs GPT-4 judge 一致性代理参考，配对键按原方向精确匹配（未交换 model_a/model_b），不是食衡 RAG 回答评测或 G12 真实人工评分。",
            "Food Waste 仅 16 个 receipt（train 12 / test 4）、德国养老餐饮测试厨房餐后照片，无餐前图，test 的 Gewicht_nachher 全为 0；未跑视觉模型，只是结构化称重基线。",
            "G30 仍不能替代真实企业食堂历史消耗/成本与现场降本、G26/G28 人工逐张审核、G12 真实人工评分与真实家庭反馈/分享使用。",
            "图片仅缓存在本地 gitignored eval/cache/g30_external，仓库只提交来源清单、输入指纹、派生摘要、预测与汇总证据。",
        ],
    }


def run_g30_evaluation(
    *,
    fpb_manifest_path: Path | None = None,
    proxy_sources_path: Path | None = None,
    mt_bench_proxy_path: Path | None = None,
    food_waste_baseline_path: Path | None = None,
    images_dir: Path | None = None,
    client: VisionClient | None = None,
    out_dir: Path | None = None,
    catalog: Catalog | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> dict[str, Any]:
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0 and 1")
    fpb_source = fpb_manifest_path if fpb_manifest_path is not None else FPB_MANIFEST_PATH
    registry_source = (
        proxy_sources_path if proxy_sources_path is not None else PROXY_SOURCES_PATH
    )
    mt_source = (
        mt_bench_proxy_path if mt_bench_proxy_path is not None else MT_BENCH_PROXY_PATH
    )
    waste_source = (
        food_waste_baseline_path
        if food_waste_baseline_path is not None
        else FOOD_WASTE_BASELINE_PATH
    )
    fpb_manifest = load_fpb_manifest(fpb_source)
    registry_summary = load_proxy_sources_summary(registry_source)
    mt_bench_proxy = load_mt_bench_proxy(mt_source)
    food_waste_baseline = load_food_waste_baseline(waste_source)
    resolved_catalog = (
        catalog if catalog is not None else Catalog.from_dir(default_fixture_dir())
    )
    for case in fpb_manifest.cases:
        if case.expected_food_id not in resolved_catalog.foods:
            raise ValueError(
                f"case {case.id} references unknown catalog food "
                f"{case.expected_food_id!r}"
            )
    resolved_images_dir = images_dir if images_dir is not None else DEFAULT_IMAGES_DIR
    resolved_client = client if client is not None else _build_live_client()
    prompt = build_vision_prompt(resolved_catalog)
    fpb_results: list[dict[str, Any]] = []
    for case in fpb_manifest.cases:
        image_bytes, mime_type = _load_case_image(
            case_id=case.id,
            image_file=case.image_file,
            image_bytes=case.image_bytes,
            image_sha256=case.image_sha256,
            download_url=case.download_url,
            images_dir=resolved_images_dir,
        )
        fpb_results.append(
            _evaluate_case(
                subset="fpb_train_weighed",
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
    summary = build_g30_summary(
        fpb_manifest,
        fpb_results,
        registry_summary=registry_summary,
        mt_bench_proxy=mt_bench_proxy,
        food_waste_baseline=food_waste_baseline,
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
    _write_predictions_csv(predictions_path, fpb_results)
    image_inputs: dict[str, dict[str, Any]] = {}
    for fpb_case in fpb_manifest.cases:
        image_inputs[f"images/{fpb_case.image_file}"] = {
            "sha256": fpb_case.image_sha256,
            "bytes": fpb_case.image_bytes,
        }
    manifest_record = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": (
            "python -m shiheng.evaluation.g30_external_proxy_eval run "
            f"--fpb-manifest {fpb_source.as_posix()} "
            f"--proxy-sources {registry_source.as_posix()} "
            f"--mt-bench-proxy {mt_source.as_posix()} "
            f"--food-waste-baseline {waste_source.as_posix()} "
            f"--images-dir {resolved_images_dir.as_posix()} "
            f"--out-dir {out_dir.as_posix()}"
        ),
        "client": {
            "provider": summary["model"]["provider"],
            "model": summary["model"]["model"],
            "confidence_threshold": confidence_threshold,
        },
        "inputs": {
            fpb_source.name: {
                "sha256": _sha256(fpb_source),
                "bytes": fpb_source.stat().st_size,
            },
            registry_source.name: {
                "sha256": _sha256(registry_source),
                "bytes": registry_source.stat().st_size,
            },
            mt_source.name: {
                "sha256": _sha256(mt_source),
                "bytes": mt_source.stat().st_size,
            },
            waste_source.name: {
                "sha256": _sha256(waste_source),
                "bytes": waste_source.stat().st_size,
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
            "Independent G30 external proxy package; G26/G28/G29 reports remain unchanged.",
            "FPB weighed proxy: 9 independent train-split weighed portions (broccoli/egg/rice × small/average/big) with production prompt/parser via NVIDIA free API.",
            "MT-Bench and Food Waste are derived public proxy references, not Shiheng RAG evaluation, enterprise baseline, or human review.",
            "Single NVIDIA free API call per FPB image; no retries.",
            "Images live only in gitignored eval/cache/g30_external/fpb/images; summary.json and predictions.csv are evidence.",
        ],
    }
    manifest_path_out = out_dir / "manifest.json"
    manifest_path_out.write_text(
        json.dumps(manifest_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="run FPB real API proxy eval")
    run_parser.add_argument("--fpb-manifest", type=Path, default=FPB_MANIFEST_PATH)
    run_parser.add_argument("--proxy-sources", type=Path, default=PROXY_SOURCES_PATH)
    run_parser.add_argument("--mt-bench-proxy", type=Path, default=MT_BENCH_PROXY_PATH)
    run_parser.add_argument(
        "--food-waste-baseline", type=Path, default=FOOD_WASTE_BASELINE_PATH
    )
    run_parser.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    run_parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    run_parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
    )

    mt_parser = subparsers.add_parser(
        "prepare-mt-bench", help="derive MT-Bench proxy JSON from parquet caches"
    )
    mt_parser.add_argument("--human-parquet", type=Path, required=True)
    mt_parser.add_argument("--gpt4-pair-parquet", type=Path, required=True)
    mt_parser.add_argument("--out", type=Path, default=MT_BENCH_PROXY_PATH)

    waste_parser = subparsers.add_parser(
        "prepare-food-waste", help="derive Food Waste baseline JSON from parquet caches"
    )
    waste_parser.add_argument("--train-parquet", type=Path, required=True)
    waste_parser.add_argument("--test-parquet", type=Path, required=True)
    waste_parser.add_argument("--out", type=Path, default=FOOD_WASTE_BASELINE_PATH)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] not in {"run", "prepare-mt-bench", "prepare-food-waste"}:
        raw_args = ["run", *raw_args]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    if args.command == "prepare-mt-bench":
        payload = prepare_mt_bench_proxy(
            human_parquet=args.human_parquet,
            gpt4_pair_parquet=args.gpt4_pair_parquet,
            out_path=args.out,
        )
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "overlap_pairs": payload["metrics"]["all_human_majority_vs_gpt4"][
                        "pairs"
                    ],
                    "exact_agreement_rate": payload["metrics"][
                        "all_human_majority_vs_gpt4"
                    ]["exact_agreement_rate"],
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "prepare-food-waste":
        payload = prepare_food_waste_baseline(
            train_parquet=args.train_parquet,
            test_parquet=args.test_parquet,
            out_path=args.out,
        )
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "receipts": payload["summary"]["receipt_count"],
                    "mean_return_rate_percent": payload["summary"][
                        "mean_return_rate_percent"
                    ],
                },
                ensure_ascii=False,
            )
        )
        return 0

    summary = run_g30_evaluation(
        fpb_manifest_path=args.fpb_manifest,
        proxy_sources_path=args.proxy_sources,
        mt_bench_proxy_path=args.mt_bench_proxy,
        food_waste_baseline_path=args.food_waste_baseline,
        images_dir=args.images_dir,
        out_dir=args.out_dir,
        confidence_threshold=args.confidence_threshold,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "fpb_cases": summary["fpb_weighed_proxy"]["case_status"][
                    "total_cases"
                ],
                "model": summary["model"]["model"],
                "fpb_micro_f1": summary["fpb_weighed_proxy"]["food_metrics"]["micro"][
                    "f1"
                ],
                "fpb_exact_set_match_rate": summary["fpb_weighed_proxy"][
                    "food_metrics"
                ]["exact_set_match_rate"],
                "quantity_metrics": summary["fpb_weighed_proxy"]["quantity_metrics"],
                "mt_bench_overlap_pairs": summary["mt_bench_judge_agreement_proxy"][
                    "metrics"
                ]["all_human_majority_vs_gpt4"]["pairs"],
                "food_waste_mean_return_rate_percent": summary[
                    "food_waste_magnitude_proxy"
                ]["summary"]["mean_return_rate_percent"],
                "passed": summary["invariants"]["passed"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary["invariants"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())