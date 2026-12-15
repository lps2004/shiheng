"""G6 evaluation harness: 200 synthetic households x 3 rounds.

What this measures
------------------
- plan success / infeasibility / verifier rejection;
- end-to-end latency (solver + independent verifier) P50/P95/P99;
- cost, budget compliance, grocery waste, recipe diversity;
- allergen violations and failure categories;
- cold (round 1) vs warm (round 2/3) latency.

It deliberately does **not** call an LLM. G4 already measures the AI decision
points; mixing LLM latency into the planning benchmark would make the number
unreproducible and hide solver regressions.

Run a smoke first:

    python -m shiheng.evaluation.g6_eval --count 8 --edge-count 2 --repeats 1

Full P0 run (expensive; use jobs on a multi-core machine):

    python -m shiheng.evaluation.g6_eval --count 200 --repeats 3 --jobs 4
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
from typing import Any

from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.households import (
    GeneratedHousehold,
    generate_households,
)
from shiheng.planning.solver import plan_week
from shiheng.shared.errors import InfeasibleError
from shiheng.verifier.verifier import verify_plan

FIELDS = [
    "household_id",
    "split",
    "round",
    "status",
    "passed",
    "solver_status",
    "solve_ms",
    "total_ms",
    "cost_cents",
    "budget_cents",
    "cost_ratio",
    "within_budget",
    "days",
    "item_count",
    "unique_recipes",
    "main_repeat_max",
    "side_repeat_max",
    "staple_repeat_max",
    "grocery_items",
    "purchased_items",
    "waste_g",
    "allergen_violations",
    "violation_codes",
    "failure_category",
]

_FAILURE_SAMPLE_LIMIT = 20
_WORKER_CATALOG: Catalog | None = None


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * pct / 100.0
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _latency_summary(values: list[float]) -> dict[str, float]:
    return {
        "count": float(len(values)),
        "mean": round(mean(values), 3) if values else 0.0,
        "p50": round(_percentile(values, 50), 3),
        "p95": round(_percentile(values, 95), 3),
        "p99": round(_percentile(values, 99), 3),
        "max": round(max(values), 3) if values else 0.0,
    }


def _repeat_max(items: list[Any], slot: str) -> int:
    counts: dict[str, int] = {}
    for item in items:
        if item.slot != slot:
            continue
        counts[item.recipe_id] = counts.get(item.recipe_id, 0) + 1
    return max(counts.values(), default=0)


def _row_from_plan(
    *,
    household_id: str,
    split: str,
    round_index: int,
    plan: Any,
    total_ms: int,
    verifier_passed: bool,
    violations: tuple[Any, ...],
) -> dict[str, Any]:
    items = [item for day in plan.days for item in day.items]
    recipes = {item.recipe_id for item in items}
    grocery = plan.grocery
    budget_cents = grocery.budget_cents if grocery else 0
    codes = sorted({violation.code for violation in violations})
    allergen_count = sum(1 for violation in violations if violation.code == "ALLERGEN")
    return {
        "household_id": household_id,
        "split": split,
        "round": round_index,
        "status": "passed" if verifier_passed else "verification_failed",
        "passed": verifier_passed,
        "solver_status": plan.status,
        "solve_ms": plan.solve_ms,
        "total_ms": total_ms,
        "cost_cents": plan.total_cost_cents,
        "budget_cents": budget_cents,
        "cost_ratio": round(plan.total_cost_cents / budget_cents, 4) if budget_cents else 0.0,
        "within_budget": grocery.within_budget if grocery else False,
        "days": len(plan.days),
        "item_count": len(items),
        "unique_recipes": len(recipes),
        "main_repeat_max": _repeat_max(items, "main"),
        "side_repeat_max": _repeat_max(items, "side"),
        "staple_repeat_max": _repeat_max(items, "staple"),
        "grocery_items": len(grocery.items) if grocery else 0,
        "purchased_items": (
            sum(1 for item in grocery.items if item.pack_count > 0) if grocery else 0
        ),
        "waste_g": round(sum(item.waste_g for item in grocery.items), 2) if grocery else 0.0,
        "allergen_violations": allergen_count,
        "violation_codes": ";".join(codes),
        "failure_category": "" if verifier_passed else "verification_failed",
    }


def _failure_category(exc: InfeasibleError) -> str:
    codes = {violation.code for violation in exc.violations}
    if "NO_CANDIDATE" in codes:
        return "candidate_empty"
    if "UNKNOWN" in exc.message or "UNKNOWN" in codes:
        return "solver_unknown"
    if "HARD_CONSTRAINTS_INFEASIBLE" in codes:
        return "hard_constraints_infeasible"
    return "solver_infeasible"


def _run_one(task: tuple[str, int, str]) -> dict[str, Any]:
    household_id, round_index, split = task
    if _WORKER_CATALOG is None:
        raise RuntimeError("worker catalog not initialized")
    catalog = _WORKER_CATALOG
    started = time.perf_counter()
    try:
        plan = plan_week(
            catalog,
            household_id,
            time_limit_s=_worker_time_limit(),
            workers=_worker_solver_workers(),
        )
        total_ms = int((time.perf_counter() - started) * 1000)
        report = verify_plan(catalog, plan)
        return _row_from_plan(
            household_id=household_id,
            split=split,
            round_index=round_index,
            plan=plan,
            total_ms=total_ms,
            verifier_passed=report.passed,
            violations=report.violations,
        )
    except InfeasibleError as exc:
        return {
            "household_id": household_id,
            "split": split,
            "round": round_index,
            "status": "infeasible",
            "passed": False,
            "solver_status": "",
            "solve_ms": int((time.perf_counter() - started) * 1000),
            "total_ms": int((time.perf_counter() - started) * 1000),
            "cost_cents": 0,
            "budget_cents": catalog.household(household_id).weekly_budget_cents,
            "cost_ratio": 0.0,
            "within_budget": False,
            "days": 0,
            "item_count": 0,
            "unique_recipes": 0,
            "main_repeat_max": 0,
            "side_repeat_max": 0,
            "staple_repeat_max": 0,
            "grocery_items": 0,
            "purchased_items": 0,
            "waste_g": 0.0,
            "allergen_violations": 0,
            "violation_codes": ";".join(
                sorted({violation.code for violation in exc.violations})
            ),
            "failure_category": _failure_category(exc),
        }
    except Exception as exc:  # the harness must record, not crash
        return {
            "household_id": household_id,
            "split": split,
            "round": round_index,
            "status": "error",
            "passed": False,
            "solver_status": "",
            "solve_ms": int((time.perf_counter() - started) * 1000),
            "total_ms": int((time.perf_counter() - started) * 1000),
            "cost_cents": 0,
            "budget_cents": catalog.household(household_id).weekly_budget_cents,
            "cost_ratio": 0.0,
            "within_budget": False,
            "days": 0,
            "item_count": 0,
            "unique_recipes": 0,
            "main_repeat_max": 0,
            "side_repeat_max": 0,
            "staple_repeat_max": 0,
            "grocery_items": 0,
            "purchased_items": 0,
            "waste_g": 0.0,
            "allergen_violations": 0,
            "violation_codes": "",
            "failure_category": f"error:{type(exc).__name__}",
        }


_WORKER_TIME_LIMIT = 5.0
_WORKER_SOLVER_WORKERS = 8


def _worker_time_limit() -> float:
    return _WORKER_TIME_LIMIT


def _worker_solver_workers() -> int:
    return _WORKER_SOLVER_WORKERS


def _init_worker(catalog: Catalog, time_limit_s: float, solver_workers: int) -> None:
    global _WORKER_CATALOG, _WORKER_TIME_LIMIT, _WORKER_SOLVER_WORKERS
    _WORKER_CATALOG = catalog
    _WORKER_TIME_LIMIT = time_limit_s
    _WORKER_SOLVER_WORKERS = solver_workers


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    passed = [row for row in rows if row["passed"]]
    failed = [row for row in rows if not row["passed"]]
    solve_latencies = [float(row["solve_ms"]) for row in rows if row["item_count"]]
    total_latencies = [float(row["total_ms"]) for row in rows if row["item_count"]]
    costs = [float(row["cost_cents"]) for row in passed]
    budget_ratios = [float(row["cost_ratio"]) for row in passed]
    unique = [float(row["unique_recipes"]) for row in passed]
    return {
        "runs": len(rows),
        "passed": len(passed),
        "failed": len(failed),
        "success_rate": round(len(passed) / len(rows), 4) if rows else 0.0,
        "allergen_violations": sum(int(row["allergen_violations"]) for row in rows),
        "within_budget_rate": (
            round(sum(1 for row in passed if row["within_budget"]) / len(passed), 4)
            if passed
            else 0.0
        ),
        "cost_cny": {
            "mean": round(mean(costs) / 100.0, 2) if costs else 0.0,
            "max": round(max(costs) / 100.0, 2) if costs else 0.0,
        },
        "budget_ratio": {
            "mean": round(mean(budget_ratios), 4) if budget_ratios else 0.0,
            "max": round(max(budget_ratios), 4) if budget_ratios else 0.0,
        },
        "unique_recipes_mean": round(mean(unique), 2) if unique else 0.0,
        "solve_ms": _latency_summary(solve_latencies),
        "total_ms": _latency_summary(total_latencies),
        "failure_categories": {
            category: sum(1 for row in failed if row["failure_category"] == category)
            for category in sorted({str(row["failure_category"]) for row in failed})
        },
    }


def run_g6_eval(
    *,
    fixtures: Path | None = None,
    output: Path | None = None,
    count: int = 200,
    edge_count: int = 50,
    repeats: int = 3,
    seed: int = 20261215,
    time_limit_s: float = 5.0,
    solver_workers: int = 8,
    jobs: int = 1,
) -> list[dict[str, Any]]:
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    if jobs < 1:
        raise ValueError("jobs must be >= 1")

    base = Catalog.from_dir(fixtures or default_fixture_dir())
    generated = generate_households(
        base, count=count, seed=seed, edge_count=edge_count
    )
    catalog = Catalog(
        foods=list(base.foods.values()),
        recipes=list(base.recipes.values()),
        prices=list(base.prices.values()),
        households=[item.household for item in generated],
    )
    by_id = {item.household.id: item for item in generated}
    tasks = [
        (item.household.id, round_index, item.split)
        for round_index in range(1, repeats + 1)
        for item in generated
    ]

    rows: list[dict[str, Any]] = []
    if jobs == 1:
        _init_worker(catalog, time_limit_s, solver_workers)
        for task in tasks:
            rows.append(_run_one(task))
    else:
        with ProcessPoolExecutor(
            max_workers=jobs,
            initializer=_init_worker,
            initargs=(catalog, time_limit_s, solver_workers),
        ) as pool:
            rows.extend(pool.map(_run_one, tasks, chunksize=1))

    if output is None:
        output = Path(__file__).resolve().parents[3] / "eval" / "reports" / "g6"
    output.mkdir(parents=True, exist_ok=True)
    _write_outputs(output, rows, generated, by_id, count, edge_count, repeats, seed, time_limit_s, solver_workers, jobs)
    return rows


def _write_outputs(
    output: Path,
    rows: list[dict[str, Any]],
    generated: list[GeneratedHousehold],
    by_id: dict[str, GeneratedHousehold],
    count: int,
    edge_count: int,
    repeats: int,
    seed: int,
    time_limit_s: float,
    solver_workers: int,
    jobs: int,
) -> None:
    with (output / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    failed = [row for row in rows if not row["passed"]]
    with (output / "failures.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(failed[:_FAILURE_SAMPLE_LIMIT])

    manifest = {
        "synthetic": True,
        "seed": seed,
        "count": count,
        "edge_count": edge_count,
        "repeats": repeats,
        "time_limit_s": time_limit_s,
        "solver_workers": solver_workers,
        "jobs": jobs,
        "splits": {
            "test": count - edge_count,
            "edge": edge_count,
        },
        "households": [
            {
                "id": item.household.id,
                "split": item.split,
                "template_id": item.template_id,
                "profile": item.profile,
                "budget_cny": float(item.household.weekly_budget_cny),
                "members": len(item.household.members),
                "allergies": sorted(
                    {
                        allergy
                        for member in item.household.members
                        for allergy in member.allergies
                    }
                ),
                "equipment": sorted(item.household.equipment),
                "inventory_lots": len(item.household.inventory),
            }
            for item in generated
        ],
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    by_split: dict[str, list[dict[str, Any]]] = {}
    by_round: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_split.setdefault(str(row["split"]), []).append(row)
        by_round.setdefault(f"round_{row['round']}", []).append(row)

    failures = []
    for row in failed[:_FAILURE_SAMPLE_LIMIT]:
        item = by_id.get(str(row["household_id"]))
        failures.append(
            {
                **row,
                "profile": item.profile if item else {},
                "members": (
                    [
                        {
                            "age": member.age,
                            "sex": member.sex,
                            "diet": member.diet_pattern,
                            "allergies": sorted(member.allergies),
                        }
                        for member in item.household.members
                    ]
                    if item
                    else []
                ),
            }
        )

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "synthetic": True,
        "seed": seed,
        "count": count,
        "repeats": repeats,
        "time_limit_s": time_limit_s,
        "overall": _summary(rows),
        "by_split": {
            split: _summary(group) for split, group in sorted(by_split.items())
        },
        "by_round": {
            round_name: _summary(group)
            for round_name, group in sorted(by_round.items())
        },
        "cold_vs_warm": {
            "cold_total_ms": _latency_summary(
                [float(row["total_ms"]) for row in rows if row["round"] == 1 and row["item_count"]]
            ),
            "warm_total_ms": _latency_summary(
                [float(row["total_ms"]) for row in rows if row["round"] > 1 and row["item_count"]]
            ),
        },
        "failures": failures,
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the G6 200-household evaluation")
    parser.add_argument("--fixtures", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--edge-count", type=int, default=50)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--time-limit", type=float, default=5.0)
    parser.add_argument("--solver-workers", type=int, default=8)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    rows = run_g6_eval(
        fixtures=args.fixtures,
        output=args.out,
        count=args.count,
        edge_count=args.edge_count,
        repeats=args.repeats,
        seed=args.seed,
        time_limit_s=args.time_limit,
        solver_workers=args.solver_workers,
        jobs=args.jobs,
    )
    summary = _summary(rows)
    print(
        f"runs={summary['runs']} passed={summary['passed']} "
        f"success={summary['success_rate']:.2%} "
        f"P50={summary['total_ms']['p50']}ms P95={summary['total_ms']['p95']}ms "
        f"P99={summary['total_ms']['p99']}ms"
    )
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())