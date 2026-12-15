"""G4-2 AI evaluation: fixed plan set, repeated calls, latency/token/fallback metrics.

This harness is intentionally separate from unit tests: it calls a real LLM and
writes a reproducible report. It is not part of pytest and must not be treated as
a CI gate.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from shiheng.ai.ollama import OllamaChatClient
from shiheng.ai.service import PlanInsightService
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.shared.errors import InfeasibleError, VerificationFailedError


@dataclass(frozen=True)
class Case:
    name: str
    plan_id: str


def _pct(values: list[int], percentile: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((percentile / 100) * (len(ordered) - 1))))
    return ordered[index]


def _build_cases(
    catalog: Catalog,
    planning: PlanningService,
    *,
    per_household: int = 7,
    time_limit_s: float = 3.0,
) -> list[Case]:
    cases: list[Case] = []
    for household_id in ("h1", "h2", "h3"):
        base = planning.generate(household_id, time_limit_s=time_limit_s)
        cases.append(Case(f"{household_id}-base", base.id))
        variants: list[dict[str, object]] = [
            {"budget_cny": Decimal("0.50") * catalog.household(household_id).weekly_budget_cny},
            {"budget_cny": Decimal("0.75") * catalog.household(household_id).weekly_budget_cny},
            {"budget_cny": Decimal("1.25") * catalog.household(household_id).weekly_budget_cny},
            {"freeze_days": (1, 2)},
            {"freeze_days": (3, 4)},
            {"freeze_days": (5, 6)},
        ]
        for index, kwargs in enumerate(variants[: max(0, per_household - 1)], start=1):
            try:
                variant = planning.replan(
                    base.id,
                    time_limit_s=time_limit_s,
                    **kwargs,  # type: ignore[arg-type]
                )
            except (InfeasibleError, VerificationFailedError):
                continue
            cases.append(Case(f"{household_id}-v{index}", variant.id))
    return cases


def _run(
    service: PlanInsightService,
    cases: list[Case],
    *,
    repeats: int,
    out_dir: Path,
) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    report_path = out_dir / "metrics.csv"
    with report_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "kind",
                "case",
                "plan_id",
                "repeat",
                "source",
                "fallback_reason",
                "llm_latency_ms",
                "total_latency_ms",
                "prompt_tokens",
                "completion_tokens",
                "issues",
                "applied",
                "changed_items",
                "frozen_days",
                "text_chars",
            ],
        )
        writer.writeheader()
        for case in cases:
            for repeat in range(1, repeats + 1):
                case_rows: list[dict[str, object]] = []
                try:
                    started = time.perf_counter()
                    critique = service.critique(case.plan_id)
                    critique_total = int((time.perf_counter() - started) * 1000)
                    case_rows.append(
                        _row(
                            "critique",
                            case,
                            repeat,
                            critique.meta,
                            total_latency_ms=critique_total,
                            issues=len(critique.critique.issues),
                        )
                    )
                    started = time.perf_counter()
                    explanation = service.explain(case.plan_id)
                    explanation_total = int((time.perf_counter() - started) * 1000)
                    case_rows.append(
                        _row(
                            "explanation",
                            case,
                            repeat,
                            explanation.meta,
                            total_latency_ms=explanation_total,
                            text_chars=len(explanation.text),
                        )
                    )
                    started = time.perf_counter()
                    improvement = service.improve(case.plan_id, time_limit_s=5.0)
                    improvement_total = int((time.perf_counter() - started) * 1000)
                    case_rows.append(
                        _row(
                            "improvement",
                            case,
                            repeat,
                            improvement.meta,
                            total_latency_ms=improvement_total,
                            applied=improvement.applied,
                            changed_items=improvement.changed_items,
                            frozen_days=",".join(str(day) for day in improvement.frozen_days),
                        )
                    )
                except Exception as exc:
                    case_rows.append(
                        {
                            "kind": "error",
                            "case": case.name,
                            "plan_id": case.plan_id,
                            "repeat": repeat,
                            "source": "error",
                            "fallback_reason": type(exc).__name__,
                            "llm_latency_ms": None,
                            "total_latency_ms": int((time.perf_counter() - started) * 1000),
                            "prompt_tokens": None,
                            "completion_tokens": None,
                            "issues": None,
                            "applied": None,
                            "changed_items": None,
                            "frozen_days": "",
                            "text_chars": None,
                        }
                    )
                for row in case_rows:
                    rows.append(row)
                for row in case_rows:
                    writer.writerow(row)
                handle.flush()
    return _summarize(rows, cases)


def _row(
    kind: str,
    case: Case,
    repeat: int,
    meta: object,
    *,
    total_latency_ms: int,
    issues: int | None = None,
    applied: bool | None = None,
    changed_items: int | None = None,
    frozen_days: str = "",
    text_chars: int | None = None,
) -> dict[str, object]:
    return {
        "kind": kind,
        "case": case.name,
        "plan_id": case.plan_id,
        "repeat": repeat,
        "source": meta.source,  # type: ignore[attr-defined]
        "fallback_reason": meta.fallback_reason,  # type: ignore[attr-defined]
        "llm_latency_ms": meta.latency_ms,  # type: ignore[attr-defined]
        "total_latency_ms": total_latency_ms,
        "prompt_tokens": meta.prompt_tokens,  # type: ignore[attr-defined]
        "completion_tokens": meta.completion_tokens,  # type: ignore[attr-defined]
        "issues": issues,
        "applied": applied,
        "changed_items": changed_items,
        "frozen_days": frozen_days,
        "text_chars": text_chars,
    }


def _as_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _summarize(rows: list[dict[str, object]], cases: list[Case]) -> dict[str, object]:
    summary: dict[str, object] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "cases": len(cases),
        "rows": len(rows),
        "cost_note": "local Ollama; electricity/hardware depreciation not counted; not a cloud API cost.",
        "kinds": {},
    }
    kinds: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        kinds.setdefault(str(row["kind"]), []).append(row)
    for kind, kind_rows in sorted(kinds.items()):
        latencies = [
            value for row in kind_rows if (value := _as_int(row["total_latency_ms"])) is not None
        ]
        llm_latencies = [
            value for row in kind_rows if (value := _as_int(row["llm_latency_ms"])) is not None
        ]
        llm_rows = [row for row in kind_rows if row["source"] == "llm"]
        prompt_tokens = [
            value for row in kind_rows if (value := _as_int(row["prompt_tokens"])) is not None
        ]
        completion_tokens = [
            value
            for row in kind_rows
            if (value := _as_int(row["completion_tokens"])) is not None
        ]
        kind_summary: dict[str, object] = {
            "count": len(kind_rows),
            "llm_count": len(llm_rows),
            "fallback_count": len(kind_rows) - len(llm_rows),
            "fallback_rate": round((len(kind_rows) - len(llm_rows)) / len(kind_rows), 4)
            if kind_rows
            else None,
            "schema_valid_rate": round(len(llm_rows) / len(kind_rows), 4) if kind_rows else None,
            "latency_ms_p50": _pct(latencies, 50),
            "latency_ms_p95": _pct(latencies, 95),
            "latency_ms_mean": round(statistics.fmean(latencies), 1) if latencies else None,
            "llm_latency_ms_p50": _pct(llm_latencies, 50),
            "llm_latency_ms_p95": _pct(llm_latencies, 95),
            "prompt_tokens_total": sum(prompt_tokens),
            "completion_tokens_total": sum(completion_tokens),
        }
        if kind == "critique":
            issue_counts = [
                value for row in llm_rows if (value := _as_int(row["issues"])) is not None
            ]
            kind_summary["avg_issues"] = (
                round(statistics.fmean(issue_counts), 2) if issue_counts else None
            )
        if kind == "explanation":
            kind_summary["grounded_rate"] = kind_summary["schema_valid_rate"]
        if kind == "improvement":
            applied = [row for row in kind_rows if row["applied"] is True]
            kind_summary["applied_rate"] = (
                round(len(applied) / len(kind_rows), 4) if kind_rows else None
            )
            changed = [
                value
                for row in applied
                if (value := _as_int(row["changed_items"])) is not None
            ]
            kind_summary["avg_changed_items"] = (
                round(statistics.fmean(changed), 2) if changed else None
            )
        summary["kinds"][kind] = kind_summary  # type: ignore[index]
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="G4-2 AI evaluation against a real Ollama model")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--timeout-s", type=float, default=120.0)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--per-household", type=int, default=7)
    parser.add_argument("--out-dir", default="eval/reports/g4")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    db_path = out_dir / "eval.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    catalog = Catalog.from_dir(default_fixture_dir())
    db = Database(f"sqlite:///{db_path.as_posix()}")
    db.create_all()
    plans = SqlAlchemyPlanRepository(db)
    planning = PlanningService(catalog, plans, default_time_limit_s=3.0, solver_workers=8)
    service = PlanInsightService(
        catalog,
        plans,
        SqlAlchemyAIRunRepository(db),
        OllamaChatClient(base_url=args.base_url, model=args.model, timeout_s=args.timeout_s),
        planning,
    )
    try:
        cases = _build_cases(catalog, planning, per_household=args.per_household)
        print(f"cases={len(cases)} repeats={args.repeats} model={args.model}")
        summary = _run(service, cases, repeats=args.repeats, out_dir=out_dir)
        (out_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        db.dispose()


if __name__ == "__main__":
    raise SystemExit(main())