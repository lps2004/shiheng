"""G7 evaluation harness: canteen (B) 28-day report.

What this measures
------------------
- baseline: 10 runs of the full P0 pipeline (solve -> independent verifier ->
  report build/consistency check) on the synthetic 800-diner canteen fixture;
- boundaries: 10 perturbed canteens (tight budget / capacity / labor /
  repetition / cuisine streak) to prove the pipeline never returns a menu that
  violates hard constraints: it either passes the verifier or returns a
  conflict-diagnosis record with no menu.

Run:

    python -m shiheng.evaluation.g7_eval --runs 10 --out eval/reports/g7
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from statistics import mean
from typing import Any

from shiheng.application.canteen_report_service import CanteenReportService
from shiheng.canteen.catalog import CanteenCatalog, load_canteen_catalog
from shiheng.canteen.models import (
    CanteenReport,
    CanteenReportSummary,
    CycleMenuDraft,
    CycleMenuEntry,
)
from shiheng.canteen.verifier import verify_cycle_menu

BOUNDARY_FIELDS = [
    "scenario",
    "status",
    "solver_status",
    "conflict_groups",
    "violations",
    "solve_ms",
    "total_ms",
    "menu_days",
    "nutrition_checks",
    "nutrition_passed",
    "consistent",
    "invariant_ok",
]

BASELINE_FIELDS = [
    "run",
    "status",
    "solver_status",
    "consistent",
    "verifier_passed",
    "violations",
    "entries",
    "unique_dishes",
    "menu_days",
    "nutrition_checks",
    "nutrition_passed",
    "nutrition_pass_rate",
    "total_cost_cents",
    "total_budget_cents",
    "budget_utilization",
    "packaging_items",
    "waste_rate",
    "solve_ms",
    "total_ms",
]


class _MemoryRepo:
    def __init__(self) -> None:
        self.rows: list[CanteenReport] = []

    def add(self, report: CanteenReport) -> None:
        self.rows.append(report)

    def get(self, report_id: str) -> CanteenReport | None:
        return next((r for r in self.rows if r.id == report_id), None)

    def list_by_canteen(self, canteen_id: str) -> list[CanteenReportSummary]:
        return []

    def publish(
        self,
        report_id: str,
        *,
        published_at: datetime,
        note: str | None,
    ) -> bool:
        for index, report in enumerate(self.rows):
            if report.id == report_id and report.published_at is None:
                self.rows[index] = report.model_copy(
                    update={
                        "published_at": published_at,
                        "locked": True,
                        "publication_note": note,
                    }
                )
                return True
        return False


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (len(ordered) - 1) * p / 100.0
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return float(ordered[low] + (ordered[high] - ordered[low]) * frac)


def _baseline_rows(
    catalog: CanteenCatalog,
    *,
    runs: int,
    time_limit_s: float,
    workers: int,
    seed: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in range(1, runs + 1):
        repo = _MemoryRepo()
        service = CanteenReportService(
            catalog,
            repo,
            default_time_limit_s=time_limit_s,
            solver_workers=workers,
            solve_seed=seed,
        )
        started = time.perf_counter()
        report = service.generate(catalog.canteen.id)
        total_ms = int((time.perf_counter() - started) * 1000)
        summary = report.summary
        ver_ok = report.consistent and report.status == "ok"
        rows.append(
            {
                "run": run,
                "status": report.status,
                "solver_status": report.solver_status,
                "consistent": report.consistent,
                "verifier_passed": not report.violations,
                "violations": ";".join(v.code for v in report.violations),
                "entries": summary.entries if summary else 0,
                "unique_dishes": summary.unique_dishes if summary else 0,
                "menu_days": len(report.menu),
                "nutrition_checks": summary.nutrition_checks if summary else 0,
                "nutrition_passed": summary.nutrition_passed if summary else 0,
                "nutrition_pass_rate": summary.nutrition_pass_rate if summary else 0.0,
                "total_cost_cents": summary.total_cost_cents if summary else 0,
                "total_budget_cents": summary.total_budget_cents if summary else 0,
                "budget_utilization": summary.budget_utilization if summary else 0.0,
                "packaging_items": summary.packaging_items if summary else 0,
                "waste_rate": summary.waste_rate if summary else 0.0,
                "solve_ms": report.solve_ms,
                "total_ms": total_ms,
                "_ver_ok": ver_ok,
            }
        )
    return rows


def _boundary_scenarios(catalog: CanteenCatalog) -> list[tuple[str, CanteenCatalog]]:
    canteen = catalog.canteen
    scenarios: list[tuple[str, CanteenCatalog]] = []

    def with_canteen(name: str, **updates: Any) -> None:
        scenarios.append(
            (name, replace(catalog, canteen=canteen.model_copy(update=updates)))
        )

    def with_capacities(name: str, meal: str, **updates: Any) -> None:
        caps = {
            k: (v.model_copy(update=updates) if k == meal else v)
            for k, v in catalog.capacities.items()
        }
        scenarios.append((name, replace(catalog, capacities=caps)))

    with_canteen(
        "budget_half",
        budget_per_meal_cny={k: v * Decimal("0.5") for k, v in canteen.budget_per_meal_cny.items()},
    )
    with_canteen(
        "budget_tiny",
        budget_per_meal_cny={k: Decimal("0.01") for k in canteen.budget_per_meal_cny},
    )
    with_canteen("total_budget_low", total_budget_cny=Decimal("200000.00"))
    with_capacities("capacity_half_breakfast", "breakfast", max_servings_per_hour=1800)
    with_capacities("lunch_capacity_low", "lunch", max_servings_per_hour=1200)
    with_canteen("rep_one", max_dish_per_week=1)
    with_canteen("rep_two_tight", max_dish_per_week=2)
    with_canteen("streak_one", max_cuisine_streak_days=1)
    with_capacities("labor_low_breakfast", "breakfast", labor_count=2)
    with_capacities("dinner_labor_low", "dinner", labor_count=1)
    return scenarios


def _boundary_rows(
    catalog: CanteenCatalog,
    *,
    time_limit_s: float,
    workers: int,
    seed: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, perturbed in _boundary_scenarios(catalog):
        repo = _MemoryRepo()
        service = CanteenReportService(
            perturbed,
            repo,
            default_time_limit_s=time_limit_s,
            solver_workers=workers,
            solve_seed=seed,
        )
        started = time.perf_counter()
        report = service.generate(perturbed.canteen.id)
        total_ms = int((time.perf_counter() - started) * 1000)

        # Independent re-check from the persisted payload when a menu exists.
        verifier_passed = True
        if report.status == "ok":
            draft = report_draft(report, perturbed)
            verifier_passed = (
                draft is not None
                and verify_cycle_menu(perturbed, draft).passed
            )
        summary = report.summary
        invariant_ok = (
            (
                report.status == "ok"
                and report.consistent
                and summary is not None
                and len(report.menu) == perturbed.canteen.days
                and verifier_passed
            )
            or (
                report.status != "ok"
                and summary is None
                and not report.menu
                and not report.nutrition_checks
                and report.conflict_diagnosis is not None
            )
        )
        rows.append(
            {
                "scenario": name,
                "status": report.status,
                "solver_status": report.solver_status,
                "conflict_groups": ",".join(
                    report.conflict_diagnosis.conflict_groups
                )
                if report.conflict_diagnosis
                else "",
                "violations": ";".join(v.code for v in report.violations),
                "solve_ms": report.solve_ms,
                "total_ms": total_ms,
                "menu_days": len(report.menu),
                "nutrition_checks": len(report.nutrition_checks),
                "nutrition_passed": sum(1 for c in report.nutrition_checks if c.passed),
                "consistent": report.consistent,
                "invariant_ok": invariant_ok,
            }
        )
    return rows


def report_draft(
    report: CanteenReport, catalog: CanteenCatalog
) -> CycleMenuDraft | None:
    """Rebuild a CycleMenuDraft from a persisted report menu for re-verification."""
    if not report.menu:
        return None
    from datetime import UTC, date

    entries = [
        CycleMenuEntry(
            day=day.day,
            meal=meal.meal,
            slot=dish.slot,
            dish_id=dish.dish_id,
            servings=dish.servings,
        )
        for day in report.menu
        for meal in day.meals
        for dish in meal.dishes
    ]
    return CycleMenuDraft(
        id=report.id,
        canteen_id=report.canteen_id,
        start_date=date(2026, 12, 16),
        days=report.summary.days if report.summary else catalog.canteen.days,
        entries=tuple(entries),
        status="feasible",
        solve_ms=report.solve_ms,
        objective_millicents=report.objective_millicents,
        created_at=report.created_at.replace(tzinfo=UTC)
        if report.created_at.tzinfo is None
        else report.created_at,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G7 canteen report evaluation")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--time-limit", type=float, default=60.0)
    parser.add_argument("--boundary-time-limit", type=float, default=5.0)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--out", default="eval/reports/g7")
    args = parser.parse_args(argv)

    catalog = load_canteen_catalog()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    baseline = _baseline_rows(
        catalog, runs=args.runs, time_limit_s=args.time_limit,
        workers=args.workers, seed=args.seed,
    )
    boundary = _boundary_rows(
        catalog, time_limit_s=args.boundary_time_limit,
        workers=args.workers, seed=args.seed,
    )

    def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    write_csv(out / "runs.csv", baseline, BASELINE_FIELDS)
    write_csv(out / "boundaries.csv", boundary, BOUNDARY_FIELDS)

    ok_rows = [r for r in baseline if r["status"] == "ok" and r["_ver_ok"]]
    latencies = [r["total_ms"] for r in baseline]
    solve_ms = [r["solve_ms"] for r in baseline]
    inv_failures = [r["scenario"] for r in boundary if not r["invariant_ok"]]

    summary = {
        "generated_at": started_at,
        "canteen_id": catalog.canteen.id,
        "data_version": catalog.canteen.data_version,
        "synthetic": catalog.canteen.synthetic,
        "runs": len(baseline),
        "baseline": {
            "ok": len(ok_rows),
            "success_rate": round(len(ok_rows) / len(baseline), 4) if baseline else 0.0,
            "verifier_failures": sum(1 for r in baseline if not r["verifier_passed"]),
            "consistent": sum(1 for r in baseline if r["consistent"]),
            "latency_ms": {
                "p50": round(_percentile(latencies, 50), 1),
                "p95": round(_percentile(latencies, 95), 1),
                "p99": round(_percentile(latencies, 99), 1),
                "max": max(latencies) if latencies else 0,
            },
            "solve_ms": {
                "p50": round(_percentile(solve_ms, 50), 1),
                "p95": round(_percentile(solve_ms, 95), 1),
                "max": max(solve_ms) if solve_ms else 0,
            },
            "mean_cost_cents": round(mean([r["total_cost_cents"] for r in ok_rows]), 1) if ok_rows else 0,
            "mean_budget_utilization": round(
                mean([r["budget_utilization"] for r in ok_rows]), 4
            ) if ok_rows else 0.0,
            "nutrition_pass_rate": round(
                mean([r["nutrition_pass_rate"] for r in ok_rows]), 4
            ) if ok_rows else 0.0,
        },
        "boundaries": {
            "total": len(boundary),
            "ok": sum(1 for r in boundary if r["status"] == "ok"),
            "infeasible": sum(1 for r in boundary if r["status"] == "infeasible"),
            "unknown": sum(1 for r in boundary if r["status"] == "unknown"),
            "invariant_failures": inv_failures,
            "returned_violating_menu": sum(
                1 for r in boundary if r["status"] == "ok" and not r["invariant_ok"]
            ),
        },
        "targets": {
            "p95_target_ms": 60000,
            "p95_cap_ms": 90000,
            "p95_meets_target": bool(latencies) and _percentile(latencies, 95) <= 60000,
        },
    }
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / "manifest.json").write_text(
        json.dumps(
            {
                "generated_at": started_at,
                "command": "python -m shiheng.evaluation.g7_eval",
                "args": vars(args),
                "baseline_fields": BASELINE_FIELDS,
                "boundary_fields": BOUNDARY_FIELDS,
                "synthetic": True,
                "notes": "canteen P0 report-only; no LLM; fixed synthetic fixtures",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())