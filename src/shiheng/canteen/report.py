"""Build the read-only canteen report and run report-level consistency checks.

The report is a pure function of ``(catalog, draft)``: it reads the menu, the
canteen fixtures and the food/price fixtures, and never calls the solver again.
Consistency checks compare the report's own arithmetic with the independent
verifier's recomputation; if they disagree the report is marked inconsistent
and the service refuses to persist it as ``ok``.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal

from shiheng.canteen.adjustments import snapshot_from_catalog
from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    NUTRIENTS,
    AppliedAdjustment,
    CanteenParameterSnapshot,
    CanteenReport,
    CapacityMealView,
    ConflictDiagnosis,
    ConsistencyCheckView,
    CycleMenuDraft,
    CycleMenuEntry,
    MenuDayView,
    MenuDishView,
    MenuMealView,
    NutritionCheckView,
    PackagingView,
    ReportSummary,
)
from shiheng.canteen.verifier import CanteenVerification, verify_cycle_menu

_SLOT_ORDER = {"main": 0, "side": 1, "staple": 2}


def build_canteen_report(
    catalog: CanteenCatalog,
    draft: CycleMenuDraft,
    *,
    report_id: str | None = None,
    created_at: datetime | None = None,
    verification: CanteenVerification | None = None,
    conflict_diagnosis: ConflictDiagnosis | None = None,
    version: int = 1,
    objective_mode: Literal["feasible", "cost"] = "feasible",
    parent_report_id: str | None = None,
    adjustments: list[AppliedAdjustment] | None = None,
    parameters: CanteenParameterSnapshot | None = None,
) -> CanteenReport:
    facts = catalog.facts()
    ver = verification or verify_cycle_menu(catalog, draft)
    canteen = catalog.canteen
    days = canteen.days
    diner_count = canteen.diner_count

    by_day_meal: dict[tuple[int, str], list[CycleMenuEntry]] = defaultdict(list)
    for entry in draft.entries:
        by_day_meal[(entry.day, entry.meal)].append(entry)

    menu: list[MenuDayView] = []
    nutrition_checks: list[NutritionCheckView] = []
    capacity: list[CapacityMealView] = []
    report_total_millicents = 0
    nutrition_passed = 0

    for day in range(1, days + 1):
        meal_views: list[MenuMealView] = []
        day_millicents = 0
        for meal in canteen.meals:
            entries = sorted(
                by_day_meal.get((day, meal), []),
                key=lambda e: (_SLOT_ORDER.get(facts[e.dish_id].slot, 9), e.dish_id),
            )
            dishes: list[MenuDishView] = []
            meal_totals: dict[str, float] = {n: 0.0 for n in NUTRIENTS}
            meal_millicents = 0
            labor = 0
            for entry in entries:
                f = facts[entry.dish_id]
                dishes.append(
                    MenuDishView(
                        dish_id=f.dish_id,
                        name=f.name,
                        slot=f.slot,
                        cuisine=f.cuisine,
                        servings=entry.servings,
                        cost_cents_per_serving=f.cost_cents_per_serving,
                        allergens=f.allergens,
                    )
                )
                for n in NUTRIENTS:
                    meal_totals[n] += getattr(f.nutrition_per_serving, n)
                meal_millicents += f.cost_millicents
                labor += f.batches_required * f.time_minutes

            for std in catalog.standards_for(meal):
                actual = meal_totals[std.nutrient]
                passed = std.contains(actual)
                nutrition_passed += 1 if passed else 0
                nutrition_checks.append(
                    NutritionCheckView(
                        day=day,
                        meal=meal,
                        nutrient=std.nutrient,
                        actual=round(actual, 4),
                        min_value=std.min_value,
                        max_value=std.max_value,
                        unit=std.unit,
                        passed=passed,
                    )
                )

            cap = catalog.capacity(meal)
            capacity.append(
                CapacityMealView(
                    day=day,
                    meal=meal,
                    dishes=len(entries),
                    servings=len(entries) * diner_count,
                    max_servings=cap.max_servings,
                    labor_minutes=labor,
                    labor_capacity_minutes=cap.labor_minutes,
                )
            )
            day_millicents += meal_millicents * diner_count
            meal_views.append(
                MenuMealView(
                    meal=meal,
                    dishes=dishes,
                    cost_cents_per_serving=round(meal_millicents / 1000),
                    nutrition_per_serving={
                        n: round(v, 2) for n, v in meal_totals.items()
                    },
                )
            )
        report_total_millicents += day_millicents
        menu.append(
            MenuDayView(day=day, meals=meal_views, cost_cents=round(day_millicents / 1000))
        )

    packaging = [
        PackagingView(
            food_id=row.food_id,
            name=row.name,
            required_g=row.required_g,
            pack_size_g=row.pack_size_g,
            packs=row.packs,
            purchase_g=row.purchase_g,
            waste_g=row.waste_g,
            cost_cents=row.cost_cents,
        )
        for row in ver.packaging
    ]
    total_waste = sum(p.waste_g for p in packaging)
    total_purchase = sum(p.purchase_g for p in packaging)
    total_packaging_cost = sum(p.cost_cents for p in packaging)

    summary = ReportSummary(
        days=days,
        diner_count=diner_count,
        entries=len(draft.entries),
        unique_dishes=len({e.dish_id for e in draft.entries}),
        total_cost_cents=round(report_total_millicents / 1000),
        total_budget_cents=canteen.total_budget_cents,
        budget_utilization=round(
            report_total_millicents / 1000 / canteen.total_budget_cents, 4
        ),
        per_diner_day_cost_cents=round(
            report_total_millicents / 1000 / diner_count / days
        ),
        nutrition_checks=len(nutrition_checks),
        nutrition_passed=nutrition_passed,
        nutrition_pass_rate=round(nutrition_passed / len(nutrition_checks), 4),
        capacity_checks=len(capacity),
        packaging_items=len(packaging),
        packaging_packs=sum(p.packs for p in packaging),
        packaging_cost_cents=total_packaging_cost,
        waste_g=round(total_waste, 3),
        waste_rate=round(total_waste / total_purchase, 4) if total_purchase else 0.0,
    )

    checks: list[ConsistencyCheckView] = [
        _check(
            "report_cost_equals_verifier",
            summary.total_cost_cents == ver.total_cost_cents,
            f"report {summary.total_cost_cents} cents vs verifier {ver.total_cost_cents} cents",
        ),
        _check(
            "report_nutrition_passed_equals_verifier",
            summary.nutrition_passed == ver.nutrition_passed
            and summary.nutrition_checks == ver.nutrition_checks,
            f"report {summary.nutrition_passed}/{summary.nutrition_checks} vs verifier "
            f"{ver.nutrition_passed}/{ver.nutrition_checks}",
        ),
        _check(
            "report_entries_equal_draft",
            summary.entries == len(draft.entries)
            == sum(len(m.dishes) for d in menu for m in d.meals),
            f"summary {summary.entries}, draft {len(draft.entries)}",
        ),
        _check(
            "report_capacity_rows",
            len(capacity) == days * len(canteen.meals),
            f"{len(capacity)} rows for {days} x {len(canteen.meals)} meals",
        ),
        _check(
            "packaging_required_g_equals_verifier",
            all(
                abs(
                    p.required_g
                    - float(ver.total_required_grams.get(p.food_id, 0.0))
                )
                <= 1e-3
                for p in packaging
            ),
            f"{len(packaging)} foods cross-checked",
        ),
        _check(
            "report_violations_equal_verifier",
            len(ver.violations) == 0 if ver.passed else len(ver.violations) > 0,
            f"verifier violations {len(ver.violations)}",
        ),
    ]
    consistent = all(c.passed for c in checks)

    status: Literal["ok", "infeasible", "unknown"] = (
        "ok" if (ver.passed and consistent) else "infeasible"
    )
    if not ver.passed and ver.violations and all(
        v.code in ("SOLVER_UNKNOWN",) for v in ver.violations
    ):
        status = "unknown"

    return CanteenReport(
        id=report_id or f"creport-{uuid.uuid4().hex[:8]}",
        canteen_id=canteen.id,
        canteen_name=canteen.name,
        status=status,
        created_at=created_at or datetime.now(UTC),
        version=version,
        objective_mode=objective_mode,
        parent_report_id=parent_report_id,
        adjustments=list(adjustments or []),
        parameters=parameters if parameters is not None else snapshot_from_catalog(catalog),
        data_version=canteen.data_version,
        synthetic=canteen.synthetic,
        solver_status=draft.status,
        solve_ms=draft.solve_ms,
        objective_millicents=draft.objective_millicents,
        summary=summary if status == "ok" else None,
        menu=menu if status == "ok" else [],
        nutrition_checks=nutrition_checks if status == "ok" else [],
        capacity=capacity if status == "ok" else [],
        packaging=packaging if status == "ok" else [],
        violations=list(ver.violations),
        consistency_checks=checks,
        consistent=consistent and ver.passed,
        conflict_diagnosis=conflict_diagnosis,
    )


def _check(name: str, passed: bool, detail: str) -> ConsistencyCheckView:
    return ConsistencyCheckView(name=name, passed=passed, detail=detail)