"""CP-SAT one-day planner with deterministic fallbacks."""

from __future__ import annotations

import time
from collections import defaultdict
from uuid import uuid4

from ortools.sat.python import cp_model

from shiheng.catalog.repository import Catalog
from shiheng.nutrition.calculator import targets_for_household
from shiheng.planning.candidates import build_candidate_set
from shiheng.planning.models import (
    MEALS,
    SLOTS,
    CandidateSet,
    MealType,
    Plan,
    PlanDay,
    PlanItem,
    SlotType,
)
from shiheng.shared.errors import InfeasibleError, Violation
from shiheng.shared.units import NUTRIENT_SCALE


def _cost_cents(catalog: Catalog, recipe_id: str, portion_units: float) -> int:
    return catalog.recipe_cost_cents(recipe_id, portion_units)


def _diagnose_infeasible(
    catalog: Catalog,
    candidates: CandidateSet,
    daily_budget_cents: int,
) -> list[Violation]:
    violations: list[Violation] = []
    for key in candidates.empty_slots():
        violations.append(
            Violation(
                code="NO_CANDIDATE",
                message=f"no candidate for {key}",
            )
        )
    if not violations:
        min_cost = 0
        for meal in MEALS:
            for slot in SLOTS:
                ids = candidates.candidates(meal, slot)
                if ids:
                    min_cost += min(
                        _cost_cents(catalog, recipe_id, candidates.portion_units)
                        for recipe_id in ids
                    )
        if min_cost > daily_budget_cents:
            violations.append(
                Violation(
                    code="BUDGET_TOO_LOW",
                    message="minimum-cost combination exceeds daily budget",
                    limit=float(daily_budget_cents),
                    actual=float(min_cost),
                )
            )
    if not violations:
        violations.append(
            Violation(
                code="HARD_CONSTRAINTS_INFEASIBLE",
                message="CP-SAT found no feasible plan for hard constraints",
            )
        )
    return violations


def plan_one_day(
    catalog: Catalog,
    household_id: str,
    *,
    time_limit_s: float = 10.0,
    workers: int = 8,
) -> Plan:
    household = catalog.household(household_id)
    candidates = build_candidate_set(catalog, household)
    if candidates.empty_slots():
        raise InfeasibleError(
            "candidate set has empty slots",
            _diagnose_infeasible(catalog, candidates, household.daily_budget_cents),
        )

    model = cp_model.CpModel()
    x: dict[tuple[MealType, SlotType, str], cp_model.IntVar] = {}
    cost_terms: list[cp_model.LinearExpr] = []

    for meal in MEALS:
        for slot in SLOTS:
            ids = candidates.candidates(meal, slot)
            if not ids:
                raise InfeasibleError(
                    f"no candidates for {meal}:{slot}",
                    [Violation(code="NO_CANDIDATE", message=f"no candidate for {meal}:{slot}")],
                )
            vars_for_slot = []
            for recipe_id in ids:
                var = model.NewBoolVar(f"x_{meal}_{slot}_{recipe_id}")
                x[(meal, slot, recipe_id)] = var
                vars_for_slot.append(var)
                cost_terms.append(
                    var * _cost_cents(catalog, recipe_id, candidates.portion_units)
                )
            model.AddExactlyOne(vars_for_slot)

    # Budget: one-day share of the weekly budget.
    model.Add(sum(cost_terms) <= household.daily_budget_cents)

    # Inventory: strict G1 model. Every ingredient must be covered by stock.
    available = household.available_grams(catalog.foods)
    usage_by_food: dict[str, list[cp_model.LinearExpr]] = defaultdict(list)
    for (_meal, _slot, recipe_id), var in x.items():
        recipe = catalog.recipe(recipe_id)
        factor = candidates.portion_units / recipe.servings
        for ingredient in recipe.ingredients:
            grams_x10 = round(ingredient.grams * factor * 10)
            usage_by_food[ingredient.food_id].append(var * grams_x10)
    for food_id, usage_terms in usage_by_food.items():
        model.Add(sum(usage_terms) <= round(available.get(food_id, 0.0) * 10))

    # Nutrition: every member's daily totals must fit the target window.
    targets = targets_for_household(household)
    for _member_id, member_target in targets.items():
        target = member_target.target
        factor = member_target.portion_factor
        nutrients = {
            "energy": ("energy_kcal", target.energy_min_kcal, target.energy_max_kcal),
            "protein": ("protein_g", target.protein_min_g, None),
            "fat": ("fat_g", target.fat_min_g, target.fat_max_g),
            "carbs": ("carbs_g", target.carbs_min_g, target.carbs_max_g),
            "sodium": ("sodium_mg", None, target.sodium_max_mg),
            "calcium": ("calcium_mg", target.calcium_min_mg, None),
            "iron": ("iron_mg", target.iron_min_mg, None),
            "vitamin_c": ("vitamin_c_mg", target.vitamin_c_min_mg, None),
        }
        for _label, (attr, low, high) in nutrients.items():
            nutrient_terms: list[cp_model.LinearExpr] = []
            for (_meal, _slot, recipe_id), var in x.items():
                snapshot = catalog.recipe_nutrients_per_serving(recipe_id)
                value = getattr(snapshot, attr) * factor * NUTRIENT_SCALE
                nutrient_terms.append(var * round(value))
            if low is not None:
                model.Add(sum(nutrient_terms) >= round(low * NUTRIENT_SCALE))
            if high is not None:
                model.Add(sum(nutrient_terms) <= round(high * NUTRIENT_SCALE))

    # Variety: main/side at most twice; staple at most three times.
    by_recipe: dict[str, list[cp_model.IntVar]] = defaultdict(list)
    for (_meal, _slot, recipe_id), var in x.items():
        by_recipe[recipe_id].append(var)
    for recipe_id, vars_for_recipe in by_recipe.items():
        slot = catalog.recipe(recipe_id).slot
        limit = 3 if slot == "staple" else 2
        model.Add(sum(vars_for_recipe) <= limit)

    model.Minimize(sum(cost_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_search_workers = workers
    started = time.perf_counter()
    status = solver.Solve(model)
    solve_ms = int((time.perf_counter() - started) * 1000)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise InfeasibleError(
            f"CP-SAT status: {solver.StatusName(status)}",
            _diagnose_infeasible(catalog, candidates, household.daily_budget_cents),
        )

    items: list[PlanItem] = []
    for meal in MEALS:
        for slot in SLOTS:
            for recipe_id in candidates.candidates(meal, slot):
                if solver.Value(x[(meal, slot, recipe_id)]) == 1:
                    items.append(
                        PlanItem(
                            meal=meal,
                            slot=slot,
                            recipe_id=recipe_id,
                            servings=candidates.portion_units,
                            cost_cents=_cost_cents(
                                catalog, recipe_id, candidates.portion_units
                            ),
                        )
                    )
                    break

    total_cost = sum(item.cost_cents for item in items)
    return Plan(
        id=f"plan-{household.id}-{uuid4().hex[:8]}",
        household_id=household.id,
        days=[PlanDay(day=1, items=items)],
        status="optimal" if status == cp_model.OPTIMAL else "feasible",
        total_cost_cents=total_cost,
        solve_ms=solve_ms,
        solver_version=getattr(cp_model, "__version__", "ortools"),
    )