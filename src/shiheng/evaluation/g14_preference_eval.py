"""G14 preference-memory evaluation on the deterministic fixture catalog.

What this measures (and nothing more):

- Using the three built-in fixture households and the default 22-recipe
  catalog, feed one explicit ``dislike`` / ``too_troublesome`` on the recipe
  that appears most in the no-preference baseline week, and one ``like`` on a
  recipe that did not appear. Each follow-up week is solved by the real
  CP-SAT solver with the same time limit, then checked by the independent
  verifier (budget, nutrition, allergies, portions, grocery).
- After clearing the profile the next week must carry
  ``preference_revision=None`` again, i.e. no preference leaks into planning.

This is a synthetic fixture scenario. It is evidence that explicit feedback
changes ordering without overriding hard constraints, not a user study.

Usage:
    python -m shiheng.evaluation.g14_preference_eval \
        --out-dir eval/reports/g14
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import FeedbackRequest, PreferenceWeights
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository
from shiheng.planning.models import Plan
from shiheng.verifier.verifier import verify_plan

EVAL_VERSION = "p1-pref-eval-v1"
DEFAULT_HOUSEHOLDS = ("h1", "h2", "h3")
SCENARIO_FIELDS = (
    "household_id",
    "scenario",
    "target_recipe",
    "signal",
    "target_count_before",
    "target_count_after",
    "total_cost_before_cents",
    "total_cost_after_cents",
    "preference_revision",
    "verified",
    "budget_ok",
    "solver_status",
    "solve_ms",
)


def _counts(plan: Plan) -> Counter[str]:
    return Counter(item.recipe_id for day in plan.days for item in day.items)


def _top_recipe(counts: Counter[str]) -> tuple[str, int]:
    recipe_id = min(counts, key=lambda key: (-counts[key], key))
    return recipe_id, counts[recipe_id]


def _budget_ok(plan: Plan) -> bool:
    grocery = plan.grocery
    if grocery is None:
        return True
    return grocery.total_cost_cents <= grocery.budget_cents * 103 // 100


def _scenario_row(
    household_id: str,
    scenario: str,
    target_recipe: str,
    signal: str,
    before_count: int,
    before_cost: int,
    plan: Plan,
    catalog: Catalog,
) -> dict[str, Any]:
    report = verify_plan(catalog, plan)
    after_counts = _counts(plan)
    return {
        "household_id": household_id,
        "scenario": scenario,
        "target_recipe": target_recipe,
        "signal": signal,
        "target_count_before": before_count,
        "target_count_after": after_counts[target_recipe],
        "total_cost_before_cents": before_cost,
        "total_cost_after_cents": plan.total_cost_cents,
        "preference_revision": plan.preference_revision,
        "verified": report.passed,
        "budget_ok": _budget_ok(plan),
        "solver_status": plan.status,
        "solve_ms": plan.solve_ms,
    }


def run_evaluation(
    *,
    households: tuple[str, ...],
    time_limit_s: float,
    workers: int,
    preference_unit_cents: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    catalog = Catalog.from_dir(default_fixture_dir())
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g14-"))
    database = Database(f"sqlite:///{temp_dir / 'eval.db'}")
    database.create_all()
    weights = PreferenceWeights()
    try:
        preference = PreferenceService(
            catalog,
            SqlAlchemyPreferenceRepository(database),
            weights=weights,
            preference_unit_cents=preference_unit_cents,
        )
        planner = PlanningService(
            catalog,
            SqlAlchemyPlanRepository(database),
            default_time_limit_s=time_limit_s,
            solver_workers=workers,
            preference_provider=preference,
            preference_unit_cents=preference_unit_cents,
        )
        rows: list[dict[str, Any]] = []
        baseline_records: list[dict[str, Any]] = []
        for household_id in households:
            baseline = planner.generate(household_id)
            baseline_counts = _counts(baseline)
            baseline_verified = verify_plan(catalog, baseline).passed
            top_recipe, top_count = _top_recipe(baseline_counts)
            absent = sorted(recipe_id for recipe_id in catalog.recipes if recipe_id not in baseline_counts)
            liked_recipe = absent[0]

            baseline_records.append(
                {
                    "household_id": household_id,
                    "baseline_total_cost_cents": baseline.total_cost_cents,
                    "baseline_distinct_recipes": len(baseline_counts),
                    "baseline_preference_revision": baseline.preference_revision,
                    "baseline_verified": baseline_verified,
                    "baseline_budget_ok": _budget_ok(baseline),
                    "top_recipe": top_recipe,
                    "top_recipe_count": top_count,
                    "liked_probe_recipe": liked_recipe,
                }
            )

            for signal in ("dislike", "too_troublesome"):
                added = preference.add_feedback(
                    household_id, FeedbackRequest(recipe_id=top_recipe, signal=signal)
                )
                ranked = planner.generate(household_id)
                row = _scenario_row(
                    household_id,
                    f"{signal}_top_recipe",
                    top_recipe,
                    signal,
                    top_count,
                    baseline.total_cost_cents,
                    ranked,
                    catalog,
                )
                row["expected_revision"] = added.profile.revision
                row["revision_matches"] = ranked.preference_revision == added.profile.revision
                rows.append(row)
                preference.clear_profile(household_id)

            added_like = preference.add_feedback(
                household_id, FeedbackRequest(recipe_id=liked_recipe, signal="like")
            )
            liked_plan = planner.generate(household_id)
            like_row = _scenario_row(
                household_id,
                "like_absent_recipe",
                liked_recipe,
                "like",
                0,
                baseline.total_cost_cents,
                liked_plan,
                catalog,
            )
            like_row["expected_revision"] = added_like.profile.revision
            like_row["revision_matches"] = liked_plan.preference_revision == added_like.profile.revision
            rows.append(like_row)

            cleared = preference.clear_profile(household_id)
            after_clear = planner.generate(household_id)
            rows.append(
                {
                    "household_id": household_id,
                    "scenario": "clear_profile",
                    "target_recipe": top_recipe,
                    "signal": "clear",
                    "target_count_before": top_count,
                    "target_count_after": _counts(after_clear)[top_recipe],
                    "total_cost_before_cents": baseline.total_cost_cents,
                    "total_cost_after_cents": after_clear.total_cost_cents,
                    "preference_revision": after_clear.preference_revision,
                    "verified": verify_plan(catalog, after_clear).passed,
                    "budget_ok": _budget_ok(after_clear),
                    "solver_status": after_clear.status,
                    "solve_ms": after_clear.solve_ms,
                    "expected_revision": cleared.revision,
                    "revision_matches": after_clear.preference_revision is None
                    and cleared.revision == 0,
                }
            )
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)

    dislike_rows = [row for row in rows if row["scenario"] == "dislike_top_recipe"]
    trouble_rows = [row for row in rows if row["scenario"] == "too_troublesome_top_recipe"]
    like_rows = [row for row in rows if row["scenario"] == "like_absent_recipe"]
    clear_rows = [row for row in rows if row["scenario"] == "clear_profile"]

    summary: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "catalog": "built-in fixture: 22 recipes / 3 households",
        "households": list(households),
        "signal_weights": weights.as_dict(),
        "preference_unit_cents": preference_unit_cents,
        "solver": {"time_limit_s": time_limit_s, "workers": workers},
        "baselines": baseline_records,
        "aggregate": {
            "baseline_verified_all": all(row["baseline_verified"] for row in baseline_records),
            "baseline_preference_revision_none_all": all(
                row["baseline_preference_revision"] is None for row in baseline_records
            ),
            "all_followup_plans_verified": all(row["verified"] for row in rows),
            "all_followup_budgets_respected": all(row["budget_ok"] for row in rows),
            "revision_matches_all": all(row["revision_matches"] for row in rows),
            "dislike_top_reduced_count": sum(
                1 for row in dislike_rows if row["target_count_after"] < row["target_count_before"]
            ),
            "dislike_top_unchanged_count": sum(
                1 for row in dislike_rows if row["target_count_after"] == row["target_count_before"]
            ),
            "too_troublesome_top_reduced_count": sum(
                1
                for row in trouble_rows
                if row["target_count_after"] < row["target_count_before"]
            ),
            "like_absent_added_count": sum(
                1 for row in like_rows if row["target_count_after"] > 0
            ),
            "clear_profile_reset_and_detached_all": all(
                row["revision_matches"] and row["preference_revision"] is None
                for row in clear_rows
            ),
        },
        "limitations": [
            "Fixture catalog and synthetic single-signal probes only; not real household logs or a user study.",
            "With all fixture ingredients in stock the solver's baseline cost is 0, so preference weights decide among cost-tied feasible plans.",
            "A dislike/too_troublesome probe may leave the target count unchanged when hard constraints leave no substitute, or when the solver reaches its time limit with a feasible-but-not-proven-optimal plan (h3 probes report solver_status=feasible); preferences are soft and never override verifier constraints.",
            "Default 50-cent preference unit is a configurable product parameter, not a calibrated willingness-to-pay estimate.",
        ],
    }
    return summary, rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SCENARIO_FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in SCENARIO_FIELDS})


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g14"))
    parser.add_argument("--households", default=",".join(DEFAULT_HOUSEHOLDS))
    parser.add_argument("--time-limit", type=float, default=4.0)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--preference-unit-cents", type=int, default=50)
    args = parser.parse_args(argv)

    households = tuple(part.strip() for part in args.households.split(",") if part.strip())
    summary, rows = run_evaluation(
        households=households,
        time_limit_s=args.time_limit,
        workers=args.workers,
        preference_unit_cents=args.preference_unit_cents,
    )
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    cases_path = out_dir / "scenarios.csv"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_csv(cases_path, rows)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "command": (
            "python -m shiheng.evaluation.g14_preference_eval "
            f"--out-dir {out_dir.as_posix()} --households {','.join(households)} "
            f"--time-limit {args.time_limit} --workers {args.workers} "
            f"--preference-unit-cents {args.preference_unit_cents}"
        ),
        "files": {
            summary_path.name: {"sha256": _sha256(summary_path), "bytes": summary_path.stat().st_size},
            cases_path.name: {"sha256": _sha256(cases_path), "bytes": cases_path.stat().st_size},
        },
        "notes": [
            "Deterministic local run: no LLM or embedding model calls.",
            "Each response's verified flag comes from the independent verifier after solving.",
            "summary.json and scenarios.csv are the evidence; manifest records their hashes.",
        ],
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["aggregate"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())