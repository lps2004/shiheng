"""G1 smoke evaluation: three households x one day."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.planning.solver import plan_one_day
from shiheng.shared.errors import InfeasibleError
from shiheng.verifier.verifier import verify_plan

FIELDS = [
    "household_id",
    "day",
    "status",
    "passed",
    "cost_cny",
    "solve_ms",
    "item_count",
    "plan_id",
    "violation_codes",
    "recipe_ids",
]


def _default_output_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "reports" / "smoke"


def run_smoke(fixtures: Path | None = None, output: Path | None = None) -> list[dict[str, object]]:
    catalog = Catalog.from_dir(fixtures or default_fixture_dir())
    rows: list[dict[str, object]] = []
    for household_id in sorted(catalog.households):
        try:
            plan = plan_one_day(catalog, household_id)
            report = verify_plan(catalog, plan)
            rows.append(
                {
                    "household_id": household_id,
                    "day": 1,
                    "status": plan.status,
                    "passed": report.passed,
                    "cost_cny": round(plan.total_cost_cny, 2),
                    "solve_ms": plan.solve_ms,
                    "item_count": len(plan.days[0].items),
                    "plan_id": plan.id,
                    "violation_codes": ";".join(sorted(report.codes())),
                    "recipe_ids": "|".join(item.recipe_id for item in plan.days[0].items),
                }
            )
        except InfeasibleError as exc:
            rows.append(
                {
                    "household_id": household_id,
                    "day": 1,
                    "status": "infeasible",
                    "passed": False,
                    "cost_cny": 0.0,
                    "solve_ms": 0,
                    "item_count": 0,
                    "plan_id": "",
                    "violation_codes": ";".join(
                        sorted({v.code for v in exc.violations})
                    ),
                    "recipe_ids": "",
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
        "households": len(rows),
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
    parser = argparse.ArgumentParser(description="Run the G1 deterministic smoke evaluation")
    parser.add_argument("--fixtures", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    rows = run_smoke(args.fixtures, args.out)
    for row in rows:
        print(
            f"{row['household_id']}: status={row['status']} passed={row['passed']} "
            f"cost=¥{row['cost_cny']} solve_ms={row['solve_ms']} "
            f"violations={row['violation_codes'] or '-'}"
        )
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())