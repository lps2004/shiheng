"""G13 evaluation enhancement: repeat-run variance and multi-model comparison.

This wraps the existing G10 guideline-RAG evaluation (``g10_eval``) without
changing its scoring predicates: each model is evaluated ``repeats`` times on
the same 100-case dataset, and the per-run summaries/cases are aggregated into
stability metrics (mean, sample standard deviation, min/max, case-status
flakiness) plus model-to-model deltas against the first model (baseline).

Usage:
    python -m shiheng.evaluation.g13_stability \
        --models qwen2.5:7b,qwen2.5:3b --repeats 3 --out-dir eval/reports/g13

Notes:
- Repeated runs use the same hand-written synthetic dataset and the same
  deterministic retrieval/verification rules as G10; only the chat model varies.
- Latency comparison is descriptive (single machine, Ollama, no token billing).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shiheng.ai.prompts import RAG_PROMPT_VERSION
from shiheng.evaluation import g10_eval

METRIC_PATHS: dict[str, tuple[str, ...]] = {
    "answerable_answered_rate_pct": ("answerable", "answered_rate_pct"),
    "answerable_false_refusal_rate_pct": ("answerable", "false_refusal_rate_pct"),
    "retrieval_hit_at_5_pct": ("answerable", "retrieval_hit_at_5_pct"),
    "retrieval_hit_at_1_pct": ("answerable", "retrieval_hit_at_1_pct"),
    "faithfulness_pct": ("faithfulness", "faithfulness_pct"),
    "citation_accuracy_pct": ("faithfulness", "citation_accuracy_pct"),
    "hallucination_rate_pct": ("faithfulness", "hallucination_rate_pct"),
    "raw_llm_claim_support_pct": ("faithfulness", "raw_llm_claim_support_pct"),
    "raw_llm_citation_valid_pct": ("faithfulness", "raw_llm_citation_valid_pct"),
    "insufficient_refusal_rate_pct": ("insufficient", "refusal_rate_pct"),
    "insufficient_false_answer_rate_pct": ("insufficient", "false_answer_rate_pct"),
    "latency_p50_ms": ("latency_ms", "p50"),
    "latency_p95_ms": ("latency_ms", "p95"),
    "latency_mean_ms": ("latency_ms", "mean"),
    "errors": ("errors",),
}


def _dig(data: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def extract_metrics(run_document: dict[str, Any]) -> dict[str, Any]:
    summary = run_document.get("summary", {})
    return {name: _dig(summary, path) for name, path in METRIC_PATHS.items()}


def _numeric_stats(values: list[float | int | None]) -> dict[str, Any]:
    present = [float(v) for v in values if isinstance(v, (int, float))]
    if not present:
        return {"mean": None, "std": None, "min": None, "max": None, "values": values}
    return {
        "mean": round(statistics.mean(present), 2),
        "std": round(statistics.stdev(present), 2) if len(present) > 1 else 0.0,
        "min": round(min(present), 2),
        "max": round(max(present), 2),
        "values": values,
    }


def _case_stability(case_runs: list[list[dict[str, str]]]) -> dict[str, Any]:
    if not case_runs:
        return {
            "total_cases": 0,
            "stable_pct": None,
            "answerable_answered_all": 0,
            "answerable_answered_all_pct": None,
            "insufficient_refused_all": 0,
            "insufficient_refused_all_pct": None,
            "flaky_cases": [],
        }
    ordered_ids = [row["id"] for row in case_runs[0]]
    kinds = {row["id"]: row.get("kind", "") for row in case_runs[0]}
    maps = [{row["id"]: row.get("status", "") for row in rows} for rows in case_runs]
    flaky: list[dict[str, Any]] = []
    stable_count = 0
    answerable_total = 0
    answerable_all_answered = 0
    insufficient_total = 0
    insufficient_all_refused = 0
    for case_id in ordered_ids:
        statuses = [mapping.get(case_id, "missing") for mapping in maps]
        stable = len(set(statuses)) == 1
        if stable:
            stable_count += 1
        else:
            flaky.append(
                {
                    "id": case_id,
                    "kind": kinds.get(case_id, ""),
                    "statuses": statuses,
                    "status_counts": dict(sorted(Counter(statuses).items())),
                }
            )
        if kinds.get(case_id) == "answerable":
            answerable_total += 1
            if all(status == "answered" for status in statuses):
                answerable_all_answered += 1
        elif kinds.get(case_id) == "insufficient":
            insufficient_total += 1
            if all(status == "refused" for status in statuses):
                insufficient_all_refused += 1
    total = len(ordered_ids)
    return {
        "total_cases": total,
        "stable_pct": round(100.0 * stable_count / total, 2),
        "answerable_answered_all": answerable_all_answered,
        "answerable_answered_all_pct": (
            round(100.0 * answerable_all_answered / answerable_total, 2)
            if answerable_total
            else None
        ),
        "insufficient_refused_all": insufficient_all_refused,
        "insufficient_refused_all_pct": (
            round(100.0 * insufficient_all_refused / insufficient_total, 2)
            if insufficient_total
            else None
        ),
        "flaky_cases": flaky,
    }


def aggregate_runs(
    run_documents: list[dict[str, Any]],
    case_runs: list[list[dict[str, str]]],
) -> dict[str, Any]:
    """Aggregate repeated G10 runs for one model.

    ``run_documents`` are the parsed ``summary.json`` files
    (``{"manifest": ..., "summary": ...}``) and ``case_runs`` are the matching
    parsed ``cases.csv`` rows in the same run order.
    """
    if not run_documents:
        raise ValueError("at least one run is required")
    if len(run_documents) != len(case_runs):
        raise ValueError("run_documents and case_runs must have the same length")
    per_run_metrics = [extract_metrics(document) for document in run_documents]
    metrics = {
        name: _numeric_stats([run[name] for run in per_run_metrics])
        for name in METRIC_PATHS
    }
    return {
        "repeats": len(run_documents),
        "runs": [
            {
                "run": index + 1,
                "metrics": per_run_metrics[index],
            }
            for index in range(len(per_run_metrics))
        ],
        "metrics": metrics,
        "case_stability": _case_stability(case_runs),
    }


def _safe_model_slug(model: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", model).strip("_")
    return slug or "model"


def run_g10_once(
    *,
    model: str,
    out_dir: Path,
    base_url: str,
    embedding_model: str,
    embedding_mode: str,
    limit: int,
    timeout: float,
    embedding_timeout: float,
) -> None:
    argv = [
        "--out-dir",
        str(out_dir),
        "--base-url",
        base_url,
        "--model",
        model,
        "--embedding-model",
        embedding_model,
        "--embedding-mode",
        embedding_mode,
        "--timeout",
        str(timeout),
        "--embedding-timeout",
        str(embedding_timeout),
    ]
    if limit > 0:
        argv.extend(["--limit", str(limit)])
    code = g10_eval.main(argv)
    if code != 0:
        raise RuntimeError(f"g10_eval exited with code {code} for model {model}")


def run_matrix(
    *,
    models: list[str],
    repeats: int,
    out_dir: Path,
    base_url: str,
    embedding_model: str,
    embedding_mode: str,
    limit: int,
    timeout: float,
    embedding_timeout: float,
) -> dict[str, Any]:
    if not models:
        raise ValueError("at least one model is required")
    if len(set(models)) != len(models):
        raise ValueError("models must be unique")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_summaries: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    first_case_count = 0
    run_records: list[dict[str, Any]] = []
    for model in models:
        run_documents: list[dict[str, Any]] = []
        case_runs: list[list[dict[str, str]]] = []
        fixed_files: list[str] = []
        for repeat_index in range(1, repeats + 1):
            run_dir = out_dir / "runs" / _safe_model_slug(model) / f"run-{repeat_index}"
            started = time.perf_counter()
            try:
                run_g10_once(
                    model=model,
                    out_dir=run_dir,
                    base_url=base_url,
                    embedding_model=embedding_model,
                    embedding_mode=embedding_mode,
                    limit=limit,
                    timeout=timeout,
                    embedding_timeout=embedding_timeout,
                )
                document = json.loads(
                    (run_dir / "summary.json").read_text(encoding="utf-8")
                )
                with (run_dir / "cases.csv").open(
                    "r", newline="", encoding="utf-8-sig"
                ) as handle:
                    cases = list(csv.DictReader(handle))
            except Exception as exc:  # record failed run and continue remaining runs
                failures.append(
                    {
                        "model": model,
                        "run": repeat_index,
                        "dir": str(run_dir),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                continue
            duration_s = round(time.perf_counter() - started, 1)
            if not first_case_count:
                first_case_count = len(cases)
            run_documents.append(document)
            case_runs.append(cases)
            fixed_files.append(str(run_dir / "summary.json"))
            run_records.append(
                {
                    "model": model,
                    "run": repeat_index,
                    "dir": str(run_dir),
                    "duration_s": duration_s,
                    "cases": len(cases),
                }
            )
        if run_documents:
            aggregate = aggregate_runs(run_documents, case_runs)
            aggregate["model"] = model
            aggregate["run_dirs"] = fixed_files
            model_summaries[model] = aggregate
        else:
            model_summaries[model] = {
                "model": model,
                "repeats": 0,
                "runs": [],
                "metrics": {},
                "case_stability": {
                    "total_cases": 0,
                    "stable_pct": None,
                    "flaky_cases": [],
                },
            }

    comparison: dict[str, Any] = {}
    baseline_model = models[0]
    baseline_metrics = model_summaries.get(baseline_model, {}).get("metrics", {})
    for model in models[1:]:
        candidate_metrics = model_summaries.get(model, {}).get("metrics", {})
        delta_values: dict[str, float | None] = {}
        for name in METRIC_PATHS:
            baseline_value = baseline_metrics.get(name, {}).get("mean")
            other_mean = candidate_metrics.get(name, {}).get("mean")
            if isinstance(baseline_value, (int, float)) and isinstance(
                other_mean, (int, float)
            ):
                delta_values[name] = round(float(other_mean) - float(baseline_value), 2)
            else:
                delta_values[name] = None
        comparison[model] = {"delta_mean_vs_baseline": delta_values}

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "baseline_model": baseline_model,
        "models": models,
        "repeats_requested": repeats,
        "limit": limit,
        "base_url": base_url,
        "embedding_model": embedding_model,
        "embedding_mode": embedding_mode,
        "prompt_version": RAG_PROMPT_VERSION,
        "case_count": first_case_count,
        "run_records": run_records,
        "failures": failures,
        "model_summaries": model_summaries,
        "comparison": comparison,
        "notes": [
            "每模型重复运行同一份 G10 手写 100 题；重复间仅 chat 模型采样变化，检索/引用校验规则不变。",
            "std 为样本标准差（n-1），repeats=1 时 std=0.0；所有数值仅作描述性统计，不做显著性宣称。",
            "case_stability 统计同一题跨重复运行的状态是否一致；flaky_cases 列出状态发生变化的题。",
            "多模型对比以第一个模型为基线给出均值差；模型均为本机 Ollama，延迟仅本机口径，无按 token 账单。",
            "题目为手写合成题，非真实用户语料；真实用户语料仍未采集。",
        ],
    }
    (out_dir / "stability_summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (out_dir / "metric_stability.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        fieldnames = ["model", "metric", "mean", "std", "min", "max", "values"]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for model in models:
            for name, stat in model_summaries.get(model, {}).get("metrics", {}).items():
                writer.writerow(
                    {
                        "model": model,
                        "metric": name,
                        "mean": stat.get("mean"),
                        "std": stat.get("std"),
                        "min": stat.get("min"),
                        "max": stat.get("max"),
                        "values": "|".join(
                            "" if value is None else str(value)
                            for value in stat.get("values", [])
                        ),
                    }
                )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="G13 repeated-run variance and multi-model RAG evaluation"
    )
    parser.add_argument(
        "--models",
        default="qwen2.5:7b",
        help="comma-separated Ollama model names; first is the comparison baseline",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--limit", type=int, default=0, help="only run first N cases (0 = all)")
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g13"))
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--embedding-model", default="bge-m3")
    parser.add_argument(
        "--embedding-mode",
        choices=["ollama", "hash"],
        default="ollama",
        help="hash = offline hashed bigram fallback (smoke only)",
    )
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--embedding-timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    models = [item.strip() for item in args.models.split(",") if item.strip()]
    if not models:
        parser.error("--models must contain at least one model")
    if args.repeats < 1:
        parser.error("--repeats must be >= 1")
    report = run_matrix(
        models=models,
        repeats=args.repeats,
        out_dir=args.out_dir,
        base_url=args.base_url,
        embedding_model=args.embedding_model,
        embedding_mode=args.embedding_mode,
        limit=args.limit,
        timeout=args.timeout,
        embedding_timeout=args.embedding_timeout,
    )
    print(
        json.dumps(
            {
                "baseline_model": report["baseline_model"],
                "models": report["models"],
                "repeats_requested": report["repeats_requested"],
                "case_count": report["case_count"],
                "failures": report["failures"],
                "model_summaries": {
                    model: {
                        "metrics": data.get("metrics", {}),
                        "case_stability": data.get("case_stability", {}),
                    }
                    for model, data in report["model_summaries"].items()
                },
                "comparison": report["comparison"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())