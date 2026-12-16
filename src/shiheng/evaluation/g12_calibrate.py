"""G12 Judge calibration: Spearman correlation between LLM judge and raters.

Requires real human ratings (wide CSV: sample_id, rater_id, clarity,
actionability, evidence_support, conciseness, no_hallucination, note). The
script never fabricates human scores: when the ratings file is missing or empty
it writes ``status=awaiting_human_ratings`` with null correlations.

AI-simulated ratings (``simulated_ratings.csv`` produced by
``g12_simulate_raters``) may only be passed with ``--ratings-kind simulated``.
That mode writes ``status=simulated_ai_ratings`` and keeps ``passed`` null; it
only validates the calibration plumbing and is not a human calibration claim.

AI-assistant proxy ratings (``assistant_proxy_ratings.csv`` requested by the
user as a temporary stand-in for human raters) may only be passed with
``--ratings-kind assistant_proxy``. That mode writes
``status=assistant_proxy_ratings`` and keeps ``passed`` null; it is a labelled
proxy reference, not a real human calibration claim.

Usage:
    python -m shiheng.evaluation.g12_calibrate \
        --judge-csv eval/reports/g12/ai_judge.csv \
        --ratings eval/reports/g12/human_ratings.csv \
        --out eval/reports/g12/judge_calibration.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DIMENSIONS: tuple[str, ...] = (
    "clarity",
    "actionability",
    "evidence_support",
    "conciseness",
    "no_hallucination",
)
THRESHOLD = 0.70
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20261216
SIMULATED_RATER_PREFIX = "sim-ai-rater-"
ASSISTANT_PROXY_RATER_PREFIX = "assistant-proxy-rater-"


def _rank(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while (
            end + 1 < len(order)
            and values[order[end + 1]] == values[order[position]]
        ):
            end += 1
        average_rank = (position + end) / 2.0 + 1.0
        for index in range(position, end + 1):
            ranks[order[index]] = average_rank
        position = end + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    """Spearman rank correlation with average ranks for ties (pure Python)."""
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    rank_x = _rank(xs)
    rank_y = _rank(ys)
    mean_x = statistics.mean(rank_x)
    mean_y = statistics.mean(rank_y)
    numerator = sum((a - mean_x) * (b - mean_y) for a, b in zip(rank_x, rank_y, strict=True))
    denom_x = sum((a - mean_x) ** 2 for a in rank_x)
    denom_y = sum((b - mean_y) ** 2 for b in rank_y)
    denominator = math.sqrt(denom_x * denom_y)
    if denominator == 0.0:
        return None
    return max(-1.0, min(1.0, numerator / denominator))


def bootstrap_ci(
    xs: list[float],
    ys: list[float],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> list[float] | None:
    """Percentile 95% CI of Spearman via paired bootstrap resampling."""
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    rng = random.Random(seed)
    estimates: list[float] = []
    for _ in range(resamples):
        indices = [rng.randrange(len(xs)) for _ in range(len(xs))]
        estimate = spearman(
            [xs[index] for index in indices],
            [ys[index] for index in indices],
        )
        if estimate is not None:
            estimates.append(estimate)
    if not estimates:
        return None
    estimates.sort()
    low_index = int(0.025 * (len(estimates) - 1))
    high_index = int(0.975 * (len(estimates) - 1))
    return [round(estimates[low_index], 4), round(estimates[high_index], 4)]


def load_judge_scores(path: Path) -> tuple[dict[tuple[str, str], int], set[str]]:
    scores: dict[tuple[str, str], int] = {}
    rubric_versions: set[str] = set()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            raw_score = (row.get("score") or "").strip()
            if not raw_score:
                continue
            dimension = (row.get("dimension") or "").strip()
            sample_id = (row.get("sample_id") or "").strip()
            if dimension not in DIMENSIONS:
                raise ValueError(f"unknown judge dimension: {dimension!r}")
            score = int(raw_score)
            if not 1 <= score <= 5:
                raise ValueError(f"judge score out of range 1-5: {score}")
            scores[(sample_id, dimension)] = score
            rubric = (row.get("rubric_version") or "").strip()
            if rubric:
                rubric_versions.add(rubric)
    return scores, rubric_versions


def load_human_ratings(path: Path) -> list[dict[str, Any]]:
    ratings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for line_number, row in enumerate(reader, start=2):
            raw_values = {dimension: (row.get(dimension) or "").strip() for dimension in DIMENSIONS}
            if all(value == "" for value in raw_values.values()):
                continue
            sample_id = (row.get("sample_id") or "").strip()
            rater_id = (row.get("rater_id") or "").strip()
            if not sample_id or not rater_id:
                raise ValueError(f"line {line_number}: sample_id and rater_id are required")
            if any(value == "" for value in raw_values.values()):
                raise ValueError(
                    f"line {line_number}: all five dimensions must be rated (1-5)"
                )
            scores: dict[str, int] = {}
            for dimension, value in raw_values.items():
                score = int(value)
                if not 1 <= score <= 5:
                    raise ValueError(
                        f"line {line_number}: {dimension} score must be 1-5, got {score}"
                    )
                scores[dimension] = score
            key = (sample_id, rater_id)
            if key in seen:
                raise ValueError(
                    f"line {line_number}: duplicate rating for {sample_id}/{rater_id}"
                )
            seen.add(key)
            ratings.append(
                {
                    "sample_id": sample_id,
                    "rater_id": rater_id,
                    "scores": scores,
                    "note": (row.get("note") or "").strip(),
                }
            )
    return ratings


def _metric_payload(
    spearman_value: float | None,
    ci: list[float] | None,
    *,
    non_human_kind: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "spearman": round(spearman_value, 4) if spearman_value is not None else None,
        "ci95": ci,
        "threshold": THRESHOLD,
        "passed": (
            None
            if non_human_kind is not None or spearman_value is None
            else bool(spearman_value >= THRESHOLD)
        ),
    }
    if non_human_kind == "simulated":
        payload["simulated_above_threshold"] = (
            bool(spearman_value >= THRESHOLD) if spearman_value is not None else None
        )
    elif non_human_kind == "assistant_proxy":
        payload["proxy_above_threshold"] = (
            bool(spearman_value >= THRESHOLD) if spearman_value is not None else None
        )
    return payload


def _source_meta(ratings_kind: str) -> dict[str, Any]:
    ratings_label = {
        "human": "human",
        "simulated": "simulated_ai",
        "assistant_proxy": "assistant_proxy_ai",
    }[ratings_kind]
    return {
        "ratings_kind": ratings_label,
        "is_real_human_calibration": ratings_kind == "human",
    }


def _empty_report(
    *,
    rubric_versions: set[str],
    ratings_kind: str,
    status: str,
    note: str,
) -> dict[str, Any]:
    non_human_kind = None if ratings_kind == "human" else ratings_kind
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "status": status,
        **_source_meta(ratings_kind),
        "rubric_version": sorted(rubric_versions),
        "n_samples": 0,
        "n_raters": 0,
        "overall": _metric_payload(None, None, non_human_kind=non_human_kind),
        "by_dimension": {
            dimension: _metric_payload(None, None, non_human_kind=non_human_kind)
            for dimension in DIMENSIONS
        },
        "disagreement_samples": [],
        "notes": [note],
    }


def compute_calibration(
    judge_scores: dict[tuple[str, str], int],
    human_ratings: list[dict[str, Any]],
    rubric_versions: set[str],
    *,
    ratings_kind: str = "human",
) -> dict[str, Any]:
    if ratings_kind not in {"human", "simulated", "assistant_proxy"}:
        raise ValueError(f"unknown ratings_kind: {ratings_kind!r}")
    non_human_kind = None if ratings_kind == "human" else ratings_kind
    if ratings_kind == "assistant_proxy" and any(
        not str(rating["rater_id"]).startswith(ASSISTANT_PROXY_RATER_PREFIX)
        for rating in human_ratings
    ):
        raise ValueError(
            "assistant_proxy calibration requires rater ids starting with "
            f"{ASSISTANT_PROXY_RATER_PREFIX!r}"
        )
    if not human_ratings:
        if ratings_kind == "simulated":
            return _empty_report(
                rubric_versions=rubric_versions,
                ratings_kind=ratings_kind,
                status="awaiting_simulated_ratings",
                note="未提供 AI 模拟评分，未计算 Spearman。",
            )
        if ratings_kind == "assistant_proxy":
            return _empty_report(
                rubric_versions=rubric_versions,
                ratings_kind=ratings_kind,
                status="awaiting_assistant_proxy_ratings",
                note="未提供 AI 助手代理评分，未计算 Spearman。",
            )
        return {
            "generated_at": datetime.now(UTC).isoformat(),
            "status": "awaiting_human_ratings",
            **_source_meta(ratings_kind),
            "rubric_version": sorted(rubric_versions),
            "n_samples": 0,
            "n_raters": 0,
            "overall": _metric_payload(None, None),
            "by_dimension": {
                dimension: _metric_payload(None, None) for dimension in DIMENSIONS
            },
            "disagreement_samples": [],
            "notes": [
                "未提供人工评分，未计算 Spearman，不宣称 Judge-人工相关性 ≥0.70。",
                "请真实评分者填写 human_ratings_template.csv 并另存为 human_ratings.csv 后重跑。",
            ],
        }
    by_sample: dict[str, list[dict[str, Any]]] = {}
    for rating in human_ratings:
        by_sample.setdefault(str(rating["sample_id"]), []).append(rating)
    judge_samples = {
        sample_id
        for sample_id, dimension in judge_scores
        if all((sample_id, dim) in judge_scores for dim in DIMENSIONS)
    }
    common = sorted(judge_samples & set(by_sample))
    n_samples = len(common)
    n_raters = len({str(rating["rater_id"]) for rating in human_ratings})
    rater_ids = sorted({str(rating["rater_id"]) for rating in human_ratings})

    if n_samples < 2:
        return {
            "generated_at": datetime.now(UTC).isoformat(),
            "status": "insufficient_matched_samples",
            **_source_meta(ratings_kind),
            "rubric_version": sorted(rubric_versions),
            "n_samples": n_samples,
            "n_raters": n_raters,
            "rater_ids": rater_ids,
            "overall": _metric_payload(None, None, non_human_kind=non_human_kind),
            "by_dimension": {
                dimension: _metric_payload(None, None, non_human_kind=non_human_kind)
                for dimension in DIMENSIONS
            },
            "disagreement_samples": [],
            "notes": ["有效配对样本不足 2 个，无法计算 Spearman。"],
        }

    judge_by_dim: dict[str, list[float]] = {dimension: [] for dimension in DIMENSIONS}
    human_by_dim: dict[str, list[float]] = {dimension: [] for dimension in DIMENSIONS}
    judge_overall: list[float] = []
    human_overall: list[float] = []
    disagreement_samples: list[dict[str, Any]] = []
    for sample_id in common:
        rows = by_sample[sample_id]
        judge_means: list[float] = []
        human_means: list[float] = []
        for dimension in DIMENSIONS:
            judge_score = float(judge_scores[(sample_id, dimension)])
            human_mean = statistics.mean(
                float(row["scores"][dimension]) for row in rows
            )
            judge_by_dim[dimension].append(judge_score)
            human_by_dim[dimension].append(human_mean)
            judge_means.append(judge_score)
            human_means.append(human_mean)
        judge_mean = statistics.mean(judge_means)
        human_mean = statistics.mean(human_means)
        judge_overall.append(judge_mean)
        human_overall.append(human_mean)
        difference = abs(judge_mean - human_mean)
        if difference > 1.0:
            rater_mean_key = (
                "proxy_mean" if ratings_kind == "assistant_proxy" else "human_mean"
            )
            if ratings_kind == "assistant_proxy":
                review_note = "需复核：Judge 与 AI 助手代理均值分歧 > 1 分（非人工结论）"
            elif ratings_kind == "simulated":
                review_note = "需人工复核：Judge 与人工均值分歧 > 1 分"
            else:
                review_note = "需人工复核：Judge 与人工均值分歧 > 1 分"
            disagreement_samples.append(
                {
                    "sample_id": sample_id,
                    "judge_mean": round(judge_mean, 2),
                    rater_mean_key: round(human_mean, 2),
                    "difference": round(difference, 2),
                    "review_note": review_note,
                }
            )
    disagreement_samples.sort(key=lambda item: (-float(item["difference"]), str(item["sample_id"])))

    by_dimension: dict[str, Any] = {}
    for dimension in DIMENSIONS:
        value = spearman(judge_by_dim[dimension], human_by_dim[dimension])
        ci = bootstrap_ci(judge_by_dim[dimension], human_by_dim[dimension])
        by_dimension[dimension] = _metric_payload(
            value, ci, non_human_kind=non_human_kind
        )
    overall_value = spearman(judge_overall, human_overall)
    overall_ci = bootstrap_ci(judge_overall, human_overall)
    rater_label = (
        "模拟评审均值"
        if ratings_kind == "simulated"
        else " AI 助手代理均值"
        if ratings_kind == "assistant_proxy"
        else "人工均值"
    )
    notes = [
        "只评文本质量，不评营养/安全真值。",
        f"overall = 每个样本五个维度均值的 Spearman；by_dimension = 单维度 Judge 分与{rater_label}（跨评分者）的 Spearman。",
        "分歧 >1 分的样本列在 disagreement_samples，"
        + (
            "仅列示供参考，不得当作人工复核结论。"
            if ratings_kind != "human"
            else "需人工复核并记录原因。"
        ),
    ]
    if ratings_kind == "simulated":
        notes.insert(
            0,
            "警告：评分由 AI 模拟评审角色生成，不是真实人工评分；本报告仅验证校准工具链，"
            "passed=null，不得据此宣称 Judge-人工相关性 ≥0.70。",
        )
    elif ratings_kind == "assistant_proxy":
        notes.insert(
            0,
            "警告：评分由 AI 助手应要求临时充当评分者生成（assistant_proxy），不是真实人工评分；"
            "本报告仅作代理参考，passed=null，不得据此宣称 Judge-人工相关性 ≥0.70。",
        )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "status": (
            "calibrated"
            if ratings_kind == "human"
            else "simulated_ai_ratings"
            if ratings_kind == "simulated"
            else "assistant_proxy_ratings"
        ),
        **_source_meta(ratings_kind),
        "rubric_version": sorted(rubric_versions),
        "n_samples": n_samples,
        "n_raters": n_raters,
        "rater_ids": rater_ids,
        "threshold": THRESHOLD,
        "bootstrap": {
            "method": "paired percentile bootstrap",
            "resamples": BOOTSTRAP_RESAMPLES,
            "seed": BOOTSTRAP_SEED,
        },
        "overall": _metric_payload(
            overall_value, overall_ci, non_human_kind=non_human_kind
        ),
        "by_dimension": by_dimension,
        "disagreement_samples": disagreement_samples,
        "notes": notes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G12 judge-human calibration")
    parser.add_argument(
        "--judge-csv", type=Path, default=Path("eval/reports/g12/ai_judge.csv")
    )
    parser.add_argument(
        "--ratings", type=Path, default=Path("eval/reports/g12/human_ratings.csv")
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("eval/reports/g12/judge_calibration.json"),
    )
    parser.add_argument(
        "--ratings-kind",
        choices=("human", "simulated", "assistant_proxy"),
        default="human",
        help=(
            "human=真实评分者；simulated=AI 模拟评分；"
            "assistant_proxy=AI 助手代理评分（后两者 passed 恒为 null，非真实人工校准）"
        ),
    )
    args = parser.parse_args(argv)

    if not args.judge_csv.exists():
        raise SystemExit(f"judge csv not found: {args.judge_csv}")
    judge_scores, rubric_versions = load_judge_scores(args.judge_csv)
    human_ratings: list[dict[str, Any]] = []
    if args.ratings.exists():
        human_ratings = load_human_ratings(args.ratings)
    if args.ratings_kind == "human" and any(
        str(rating["rater_id"]).startswith(SIMULATED_RATER_PREFIX)
        for rating in human_ratings
    ):
        raise SystemExit(
            "simulated AI rater ids found but --ratings-kind is human; "
            "pass --ratings-kind simulated (never treat simulated ratings as human calibration)"
        )
    if args.ratings_kind == "human" and any(
        str(rating["rater_id"]).startswith(ASSISTANT_PROXY_RATER_PREFIX)
        for rating in human_ratings
    ):
        raise SystemExit(
            "AI assistant proxy rater ids found but --ratings-kind is human; "
            "pass --ratings-kind assistant_proxy (never treat proxy ratings as human calibration)"
        )
    report = compute_calibration(
        judge_scores,
        human_ratings,
        rubric_versions,
        ratings_kind=args.ratings_kind,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())