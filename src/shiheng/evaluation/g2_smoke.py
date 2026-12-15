"""G2 smoke evaluation: ten households x seven days x purchasing.

The base fixture has deliberately huge pantry lots (G1 strict-stock tests).
G2 scales those lots down so the grocery list and pack rounding are exercised.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from shiheng.catalog.models import Household, InventoryLot
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.planning.solver import plan_week
from shiheng.shared.errors import InfeasibleError
from shiheng.verifier.verifier import verify_plan

FIELDS = [
    "variant",
    "household_id",
    "stock_factor",
    "status",
    "passed",
    "cost_cny",
    "budget_cny",
    "within_budget",
    "solve_ms",
    "days",
    "item_count",
    "grocery_items",
    "purchased_items",
    "waste_g",
    "violation_codes",
]

VARIANTS: tuple[tuple[str, str, float], ...] = (
    ("h1-stock03", "h1", 0.03),
    ("h1-stock05", "h1", 0.05),
    ("h1-stock08", "h1", 0.08),
    ("h1-stock12", "h1", 0.12),
    ("h2-stock03", "h2", 0.03),
    ("h2-stock05", "h2", 0.05),
    ("h2-stock08", "h2", 0.08),
    ("h3-stock03", "h3", 0.03),
    ("h3-stock05", "h3", 0.05),
    ("h3-stock08", "h3", 0.08),
)


def _scale_inventory(household: Household, factor: float) -> Household:
    lots = [
        InventoryLot(
            food_id=lot.food_id,
            grams=max(300.0, round(lot.grams * factor, 1)),
            expires_in_days=lot.expires_in_days,
            note=lot.note,
        )
        for lot in household.inventory
    ]
    return household.model_copy(update={"inventory": lots})


def _catalog_for_variant(base: Catalog, household_id: str, factor: float) -> Catalog:
    households = [
        _scale_inventory(household, factor) if household.id == household_id else household
        for household in base.households.values()
    ]
    return Catalog(
        foods=list(base.foods.values()),
        recipes=list(base.recipes.values()),
        prices=list(base.prices.values()),
        households=households,
    )


def _default_output_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "reports" / "g2"


def run_g2_smoke(
    fixtures: Path | None = None,
    output: Path | None = None,
) -> list[dict[str, object]]:
    base = Catalog.from_dir(fixtures or default_fixture_dir())
    rows: list[dict[str, object]] = []

    for variant, household_id, factor in VARIANTS:
        catalog = _catalog_for_variant(base, household_id, factor)
        household = catalog.household(household_id)
        try:
            plan = plan_week(catalog, household_id, time_limit_s=5.0, workers=8)
            report = verify_plan(catalog, plan)
            grocery = plan.grocery
            rows.append(
                {
                    "variant": variant,
                    "household_id": household_id,
                    "stock_factor": factor,
                    "status": plan.status,
                    "passed": report.passed,
                    "cost_cny": round(plan.total_cost_cny, 2),
                    "budget_cny": float(household.weekly_budget_cny),
                    "within_budget": grocery.within_budget if grocery else False,
                    "solve_ms": plan.solve_ms,
                    "days": len(plan.days),
                    "item_count": sum(len(day.items) for day in plan.days),
                    "grocery_items": len(grocery.items) if grocery else 0,
                    "purchased_items": (
                        sum(1 for item in grocery.items if item.pack_count > 0)
                        if grocery
                        else 0
                    ),
                    "waste_g": (
                        round(sum(item.waste_g for item in grocery.items), 1)
                        if grocery
                        else 0.0
                    ),
                    "violation_codes": ";".join(sorted(report.codes())),
                }
            )
        except InfeasibleError as exc:
            rows.append(
                {
                    "variant": variant,
                    "household_id": household_id,
                    "stock_factor": factor,
                    "status": "infeasible",
                    "passed": False,
                    "cost_cny": 0.0,
                    "budget_cny": float(household.weekly_budget_cny),
                    "within_budget": False,
                    "solve_ms": 0,
                    "days": 0,
                    "item_count": 0,
                    "grocery_items": 0,
                    "purchased_items": 0,
                    "waste_g": 0.0,
                    "violation_codes": ";".join(
                        sorted({violation.code for violation in exc.violations})
                    ),
                }
            )

    if output is None:
        output = _default_output_dir()
    output.mkdir(parents=True, exist_ok=True)
    csv_path = output / "metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "variants": len(rows),
        "passed": sum(1 for row in rows if row["passed"]),
        "failed": sum(1 for row in rows if not row["passed"]),
        "rows": rows,
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the G2 seven-day purchasing smoke evaluation")
    parser.add_argument("--fixtures", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    rows = run_g2_smoke(args.fixtures, args.out)
    for row in rows:
        print(
            f"{row['variant']}: status={row['status']} passed={row['passed']} "
            f"cost=¥{row['cost_cny']} budget=¥{row['budget_cny']} "
            f"purchase_items={row['purchased_items']} solve_ms={row['solve_ms']} "
            f"violations={row['violation_codes'] or '-'}"
        )
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())