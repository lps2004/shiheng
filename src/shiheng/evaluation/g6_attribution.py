"""G6 failure attribution: where the 77 failed runs come from, and why.

Two questions this module answers without touching the frozen G6 report:

1. **Profile breakdown** — which household attributes (tight budget, no
   pantry, allergies, missing oven, template) are over-represented among the
   households that failed in G6.
2. **Timeout vs. infeasible** — a failed G6 run can mean either "proved
   infeasible under hard constraints" or "CP-SAT did not find a schedule
   within the 5 s limit". Re-running the same households with a longer limit
   tells us which is which, so the report does not conflate the two.

Outputs go to ``eval/reports/g6-attribution/`` (separate from the frozen
``eval/reports/g6``): ``breakdown.json``, ``probe.csv``, ``summary.json``.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter
from typing import Any

from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.households import generate_households
from shiheng.planning.solver import plan_week
from shiheng.shared.errors import InfeasibleError
from shiheng.verifier.verifier import verify_plan

_WORKER_CATALOG: Catalog | None = None
_WORKER_TIME_LIMIT: float = 30.0
_WORKER_SOLVER_WORKERS: int = 8

PROBE_FIELDS = [
    "household_id",
    "split",
    "template_id",
    "members",
    "tight_budget",
    "has_pantry",
    "has_allergy",
    "has_oven",
    "budget_cny",
    "g6_failed_rounds",
    "outcome",
    "solver_status",
    "solve_ms",
    "violations",
]


def _init_worker(catalog: Catalog, time_limit_s: float, solver_workers: int) -> None:
    global _WORKER_CATALOG, _WORKER_TIME_LIMIT, _WORKER_SOLVER_WORKERS
    _WORKER_CATALOG = catalog
    _WORKER_TIME_LIMIT = time_limit_s
    _WORKER_SOLVER_WORKERS = solver_workers


def _probe_one(household_id: str) -> dict[str, Any]:
    if _WORKER_CATALOG is None:
        raise RuntimeError("worker catalog not initialized")
    catalog = _WORKER_CATALOG
    started = perf_counter()
    try:
        plan = plan_week(
            catalog,
            household_id,
            time_limit_s=_WORKER_TIME_LIMIT,
            workers=_WORKER_SOLVER_WORKERS,
        )
        solve_ms = int((perf_counter() - started) * 1000)
        report = verify_plan(catalog, plan)
        return {
            "outcome": "verified" if report.passed else "verification_failed",
            "solver_status": plan.status,
            "solve_ms": solve_ms,
            "violations": ";".join(sorted({v.code for v in report.violations})),
        }
    except InfeasibleError as exc:
        solve_ms = int((perf_counter() - started) * 1000)
        codes = sorted({violation.code for violation in exc.violations})
        if "UNKNOWN" in exc.message or "UNKNOWN" in codes:
            outcome = "solver_unknown"
        else:
            outcome = "infeasible"
        return {
            "outcome": outcome,
            "solver_status": "",
            "solve_ms": solve_ms,
            "violations": ";".join(codes),
        }


def build_breakdown(manifest: dict[str, Any], metrics_rows: list[dict[str, str]]) -> dict[str, Any]:
    households = {item["id"]: item for item in manifest["households"]}
    passes: dict[str, list[bool]] = defaultdict(list)
    for row in metrics_rows:
        passes[row["household_id"]].append(row["passed"] == "True")

    status: dict[str, str] = {}
    for household_id, values in passes.items():
        if all(values):
            status[household_id] = "pass_all"
        elif any(values):
            status[household_id] = "partial"
        else:
            status[household_id] = "fail_all"

    def features(household: dict[str, Any]) -> dict[str, str]:
        profile = household["profile"]
        return {
            "split": str(household["split"]),
            "template": str(household["template_id"]),
            "tight_budget": str(bool(profile["tight_budget"])),
            "has_pantry": str(bool(profile["has_pantry"])),
            "has_allergy": str(bool(profile["has_allergy"])),
            "has_oven": str("oven" in profile["equipment"]),
            "members": str(household["members"]),
        }

    factor_breakdown: dict[str, dict[str, dict[str, int]]] = {}
    for factor in ("split", "template", "tight_budget", "has_pantry", "has_allergy", "has_oven", "members"):
        buckets: dict[str, list[str]] = defaultdict(list)
        for household_id, household in households.items():
            buckets[features(household)[factor]].append(status[household_id])
        factor_breakdown[factor] = {
            value: {
                "households": len(statuses),
                "pass_all": sum(1 for item in statuses if item == "pass_all"),
                "any_fail": sum(1 for item in statuses if item != "pass_all"),
            }
            for value, statuses in sorted(buckets.items())
        }

    failed_households = [hid for hid, value in status.items() if value != "pass_all"]
    return {
        "households_total": len(households),
        "runs_total": len(metrics_rows),
        "household_status": dict(sorted(status.items())),
        "failed_households": sorted(failed_households),
        "failed_household_count": len(failed_households),
        "factor_breakdown": factor_breakdown,
    }


def run_probe(
    *,
    catalog: Catalog,
    manifest: dict[str, Any],
    metrics_rows: list[dict[str, str]],
    failed_households: list[str],
    time_limit_s: float,
    solver_workers: int,
    jobs: int,
) -> list[dict[str, Any]]:
    households = {item["id"]: item for item in manifest["households"]}
    failed_rounds: dict[str, int] = defaultdict(int)
    for row in metrics_rows:
        if row["passed"] != "True":
            failed_rounds[row["household_id"]] += 1

    tasks = sorted(failed_households)
    results: list[dict[str, Any]] = []
    if jobs == 1:
        _init_worker(catalog, time_limit_s, solver_workers)
        probed = [_probe_one(hid) for hid in tasks]
    else:
        with ProcessPoolExecutor(
            max_workers=jobs,
            initializer=_init_worker,
            initargs=(catalog, time_limit_s, solver_workers),
        ) as pool:
            probed = list(pool.map(_probe_one, tasks, chunksize=1))

    for household_id, result in zip(tasks, probed, strict=True):
        household = households[household_id]
        profile = household["profile"]
        results.append(
            {
                "household_id": household_id,
                "split": household["split"],
                "template_id": household["template_id"],
                "members": household["members"],
                "tight_budget": str(bool(profile["tight_budget"])),
                "has_pantry": str(bool(profile["has_pantry"])),
                "has_allergy": str(bool(profile["has_allergy"])),
                "has_oven": str("oven" in profile["equipment"]),
                "budget_cny": household["budget_cny"],
                "g6_failed_rounds": failed_rounds[household_id],
                **result,
            }
        )
    return results


def _summarise_probe(probe: list[dict[str, Any]]) -> dict[str, Any]:
    outcomes: dict[str, int] = defaultdict(int)
    by_split: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in probe:
        outcomes[row["outcome"]] += 1
        by_split[row["split"]][row["outcome"]] += 1
    return {
        "failed_households_probed": len(probe),
        "outcomes": dict(sorted(outcomes.items())),
        "by_split": {key: dict(sorted(value.items())) for key, value in sorted(by_split.items())},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g6-dir", type=Path, default=Path("eval/reports/g6"))
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g6-attribution"))
    parser.add_argument("--time-limit", type=float, default=30.0)
    parser.add_argument("--solver-workers", type=int, default=8)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--edge-count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261215)
    args = parser.parse_args(argv)

    manifest = json.loads((args.g6_dir / "manifest.json").read_text(encoding="utf-8"))
    with (args.g6_dir / "metrics.csv").open(encoding="utf-8", newline="") as handle:
        metrics_rows = list(csv.DictReader(handle))

    breakdown = build_breakdown(manifest, metrics_rows)
    base = Catalog.from_dir(default_fixture_dir())
    generated = generate_households(
        base, count=args.count, seed=args.seed, edge_count=args.edge_count
    )
    catalog = Catalog(
        foods=list(base.foods.values()),
        recipes=list(base.recipes.values()),
        prices=list(base.prices.values()),
        households=[item.household for item in generated],
    )
    probe = run_probe(
        catalog=catalog,
        manifest=manifest,
        metrics_rows=metrics_rows,
        failed_households=breakdown["failed_households"],
        time_limit_s=args.time_limit,
        solver_workers=args.solver_workers,
        jobs=args.jobs,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "breakdown.json").write_text(
        json.dumps(breakdown, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (args.out_dir / "probe.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PROBE_FIELDS)
        writer.writeheader()
        writer.writerows(probe)
    summary = {
        "source": str(args.g6_dir),
        "probe_time_limit_s": args.time_limit,
        "solver_workers": args.solver_workers,
        "summary": _summarise_probe(probe),
        "breakdown": breakdown["factor_breakdown"],
    }
    (args.out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(_summarise_probe(probe), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())