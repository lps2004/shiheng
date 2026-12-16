"""CP-SAT planner.

G1: one day, strict pantry stock (no purchasing).
G2: seven days, pantry stock + retail-pack purchasing, grocery list.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from ortools.sat.python import cp_model

from shiheng.catalog.repository import Catalog
from shiheng.nutrition.calculator import targets_for_household
from shiheng.planning.candidates import build_candidate_set
from shiheng.planning.models import (
    MEALS,
    SLOTS,
    CandidateSet,
    GroceryItem,
    GroceryList,
    MealType,
    Plan,
    PlanDay,
    PlanItem,
    SlotType,
)
from shiheng.shared.errors import InfeasibleError, Violation
from shiheng.shared.units import NUTRIENT_SCALE

# CP-SAT works in 0.1 g units. The verifier recomputes from the persisted
# recipe quantities and applies a 0.05 g rounding tolerance, so no global
# purchase buffer is needed: buffering every ingredient by a fixed amount made
# tight-budget households infeasible by forcing whole extra packs.
GRAM_SCALE = 10
PACK_ROUNDING_BUFFER_G = 0.0


def _cost_cents(catalog: Catalog, recipe_id: str, portion_units: float) -> int:
    return catalog.recipe_cost_cents(recipe_id, portion_units)


def _diagnose_infeasible(
    catalog: Catalog,
    candidates: CandidateSet,
    budget_cents: int,
    *,
    days: int,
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
        if min_cost * days > budget_cents:
            violations.append(
                Violation(
                    code="BUDGET_TOO_LOW",
                    message="minimum-cost combination exceeds budget",
                    limit=float(budget_cents),
                    actual=float(min_cost * days),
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


def _pack_upper_bound(
    catalog: Catalog,
    food_id: str,
    portion_units: float,
    stock_g: float,
    total_slots: int,
) -> int:
    max_recipe_grams = 0.0
    for recipe in catalog.recipes.values():
        for ingredient in recipe.ingredients:
            if ingredient.food_id == food_id:
                max_recipe_grams = max(
                    max_recipe_grams,
                    ingredient.grams * portion_units / recipe.servings,
                )
    max_usage = max_recipe_grams * total_slots
    if max_usage <= stock_g + 1e-9:
        return 0
    price = catalog.prices[food_id]
    return math.ceil((max_usage - stock_g) / price.package_grams) + 1


def _preference_objective(
    total_cost_expr: Any,
    x: dict[tuple[int, MealType, SlotType, str], cp_model.IntVar],
    preference_weights: Mapping[str, float] | None,
    preference_unit_cents: int,
) -> Any:
    """Return cost objective plus optional soft preference terms.

    With no preference weights the expression is exactly the original cost
    objective. Preference weights never touch hard constraints, budget or the
    independent verifier; they only shift the solver's choice among feasible
    plans (one weight unit is worth ``preference_unit_cents`` in the soft
    objective).
    """

    if not preference_weights:
        return total_cost_expr
    if preference_unit_cents <= 0:
        raise ValueError("preference_unit_cents must be positive")
    preference_terms: list[cp_model.LinearExpr] = []
    scaled_by_recipe: dict[str, int] = {}
    for key, var in x.items():
        recipe_id = key[3]
        if recipe_id not in scaled_by_recipe:
            raw_weight = float(preference_weights.get(recipe_id, 0.0))
            if not math.isfinite(raw_weight) or raw_weight < -2.0 or raw_weight > 2.0:
                raise ValueError("preference weight must be finite and within [-2, 2]")
            scaled_by_recipe[recipe_id] = round(raw_weight * preference_unit_cents)
        scaled = scaled_by_recipe[recipe_id]
        if scaled:
            preference_terms.append(var * (-scaled))
    if not preference_terms:
        return total_cost_expr
    return total_cost_expr + sum(preference_terms)


def _solve(
    catalog: Catalog,
    household_id: str,
    *,
    days: int,
    allow_purchase: bool,
    time_limit_s: float,
    workers: int,
    fixed_days: dict[int, PlanDay] | None = None,
    exclude_recipe_ids: frozenset[str] = frozenset(),
    preference_weights: Mapping[str, float] | None = None,
    preference_unit_cents: int = 50,
) -> Plan:
    household = catalog.household(household_id)
    candidates = build_candidate_set(
        catalog,
        household,
        require_inventory=not allow_purchase,
        exclude_recipe_ids=exclude_recipe_ids,
    )
    budget_cents = (
        household.weekly_budget_with_tolerance_cents
        if allow_purchase
        else household.daily_budget_cents
    )
    if candidates.empty_slots():
        raise InfeasibleError(
            "candidate set has empty slots",
            _diagnose_infeasible(
                catalog,
                candidates,
                budget_cents,
                days=days,
            ),
        )

    model = cp_model.CpModel()
    x: dict[tuple[int, MealType, SlotType, str], cp_model.IntVar] = {}
    item_cost_terms: list[cp_model.LinearExpr] = []
    total_slots = days * len(MEALS) * len(SLOTS)

    for day in range(1, days + 1):
        for meal in MEALS:
            for slot in SLOTS:
                ids = candidates.candidates(meal, slot)
                if not ids:
                    raise InfeasibleError(
                        f"no candidates for {meal}:{slot}",
                        [
                            Violation(
                                code="NO_CANDIDATE",
                                message=f"no candidate for {meal}:{slot}",
                            )
                        ],
                    )
                vars_for_slot = []
                for recipe_id in ids:
                    var = model.NewBoolVar(f"x_{day}_{meal}_{slot}_{recipe_id}")
                    x[(day, meal, slot, recipe_id)] = var
                    vars_for_slot.append(var)
                    item_cost_terms.append(
                        var * _cost_cents(catalog, recipe_id, candidates.portion_units)
                    )
                model.AddExactlyOne(vars_for_slot)

    if fixed_days:
        for day, plan_day in fixed_days.items():
            if day < 1 or day > days:
                raise InfeasibleError(
                    f"fixed day {day} outside planning horizon",
                    [Violation(code="FIXED_DAY_INVALID", message=f"day {day} outside 1..{days}")],
                )
            for item in plan_day.items:
                ids = candidates.candidates(item.meal, item.slot)
                if item.recipe_id not in ids:
                    raise InfeasibleError(
                        f"fixed day {day} has invalid recipe {item.recipe_id}",
                        [
                            Violation(
                                code="FIXED_DAY_INVALID",
                                message=(
                                    f"day {day} {item.meal}:{item.slot} "
                                    f"recipe {item.recipe_id} is not a candidate"
                                ),
                            )
                        ],
                    )
                model.Add(x[(day, item.meal, item.slot, item.recipe_id)] == 1)

    # Food usage, expressed in 0.1 g units to keep CP-SAT integral.
    usage_by_food: dict[str, list[cp_model.LinearExpr]] = defaultdict(list)
    for (_day, _meal, _slot, recipe_id), var in x.items():
        recipe = catalog.recipe(recipe_id)
        factor = candidates.portion_units / recipe.servings
        for ingredient in recipe.ingredients:
            grams_scaled = round(ingredient.grams * factor * GRAM_SCALE)
            usage_by_food[ingredient.food_id].append(var * grams_scaled)

    stock = household.available_grams(
        catalog.foods,
        min_shelf_life_days=1 if allow_purchase else 0,
    )

    pack_vars: dict[str, cp_model.IntVar] = {}
    total_cost_expr: cp_model.LinearExpr | int
    if allow_purchase:
        cost_terms: list[cp_model.LinearExpr] = []
        for food_id, usage_terms in usage_by_food.items():
            price = catalog.prices[food_id]
            max_packs = _pack_upper_bound(
                catalog,
                food_id,
                candidates.portion_units,
                stock.get(food_id, 0.0),
                total_slots,
            )
            packs = model.NewIntVar(0, max_packs, f"packs_{food_id}")
            pack_vars[food_id] = packs
            model.Add(
                sum(usage_terms)
                <= round(stock.get(food_id, 0.0) * GRAM_SCALE)
                + packs * round(price.package_grams * GRAM_SCALE)
                - round(PACK_ROUNDING_BUFFER_G * GRAM_SCALE)
            )
            cost_terms.append(packs * price.pack_price_cents)
        total_cost_expr = sum(cost_terms)
        model.Add(total_cost_expr <= budget_cents)
    else:
        for food_id, usage_terms in usage_by_food.items():
            model.Add(
                sum(usage_terms) <= round(stock.get(food_id, 0.0) * GRAM_SCALE)
            )
        total_cost_expr = sum(item_cost_terms)
        model.Add(total_cost_expr <= budget_cents)

    # Nutrition: every member, every day, every nutrient window.
    targets = targets_for_household(household)
    for day in range(1, days + 1):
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
                for (_day, _meal, _slot, recipe_id), var in x.items():
                    if _day != day:
                        continue
                    snapshot = catalog.recipe_nutrients_per_serving(recipe_id)
                    value = getattr(snapshot, attr) * factor * NUTRIENT_SCALE
                    nutrient_terms.append(var * round(value))
                if low is not None:
                    model.Add(
                        sum(nutrient_terms)
                        >= math.ceil((low + 0.1) * NUTRIENT_SCALE)
                    )
                if high is not None:
                    model.Add(
                        sum(nutrient_terms)
                        <= math.floor((high - 0.1) * NUTRIENT_SCALE)
                    )

    # Variety: weekly repeat caps. G1 keeps the tighter one-day caps.
    by_recipe: dict[str, list[cp_model.IntVar]] = defaultdict(list)
    for (_day, _meal, _slot, recipe_id), var in x.items():
        by_recipe[recipe_id].append(var)
    for recipe_id, vars_for_recipe in by_recipe.items():
        slot = catalog.recipe(recipe_id).slot
        limit = (
            (3 if slot == "staple" else 2)
            if days == 1
            else {"main": 4, "side": 6, "staple": 7}[slot]
        )
        model.Add(sum(vars_for_recipe) <= limit)

    model.Minimize(
        _preference_objective(
            total_cost_expr,
            x,
            preference_weights,
            preference_unit_cents,
        )
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_search_workers = workers
    started = time.perf_counter()
    status = solver.Solve(model)
    solve_ms = int((time.perf_counter() - started) * 1000)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise InfeasibleError(
            f"CP-SAT status: {solver.StatusName(status)}",
            _diagnose_infeasible(
                catalog,
                candidates,
                budget_cents,
                days=days,
            ),
        )

    plan_days: list[PlanDay] = []
    for day in range(1, days + 1):
        items: list[PlanItem] = []
        for meal in MEALS:
            for slot in SLOTS:
                for recipe_id in candidates.candidates(meal, slot):
                    if solver.Value(x[(day, meal, slot, recipe_id)]) == 1:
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
        plan_days.append(PlanDay(day=day, items=items))

    grocery: GroceryList | None = None
    if allow_purchase:
        # Compute usage on the same 0.1 g grid the solver used for the pack
        # constraint. Using unrounded floats here can make the verifier see a
        # sub-gram purchase shortfall that the integer model already covered.
        used_exact: dict[str, float] = defaultdict(float)
        for plan_day in plan_days:
            for item in plan_day.items:
                recipe = catalog.recipe(item.recipe_id)
                factor = item.servings / recipe.servings
                for ingredient in recipe.ingredients:
                    used_exact[ingredient.food_id] += (
                        round(ingredient.grams * factor * GRAM_SCALE) / GRAM_SCALE
                    )

        grocery_items: list[GroceryItem] = []
        for food_id, required_g in used_exact.items():
            packs = solver.Value(pack_vars[food_id])
            food = catalog.food(food_id)
            price = catalog.prices[food_id]
            purchase_g = packs * price.package_grams
            stock_g = stock.get(food_id, 0.0)
            stock_used = min(stock_g, required_g)
            stock_left = max(0.0, stock_g - stock_used)
            grocery_items.append(
                GroceryItem(
                    food_id=food_id,
                    name=food.name,
                    category=food.category,
                    required_g=round(required_g, 3),
                    stock_g=round(stock_g, 3),
                    stock_used_g=round(stock_used, 3),
                    stock_left_g=round(stock_left, 3),
                    inventory_uses=household.allocate_inventory(
                        food_id,
                        stock_used,
                        min_shelf_life_days=1,
                    ),
                    purchase_g=round(purchase_g, 3),
                    pack_count=packs,
                    pack_size_g=price.package_grams,
                    pack_price_cents=price.pack_price_cents,
                    cost_cents=packs * price.pack_price_cents,
                    waste_g=round(
                        max(
                            0.0,
                            purchase_g - max(0.0, required_g - stock_g),
                        ),
                        3,
                    ),
                )
            )
        grocery_items.sort(key=lambda item: (item.category, item.name))
        total_cost = sum(item.cost_cents for item in grocery_items)
        grocery = GroceryList(
            items=tuple(grocery_items),
            total_cost_cents=total_cost,
            budget_cents=household.weekly_budget_cents,
            within_budget=total_cost <= household.weekly_budget_with_tolerance_cents,
        )
    else:
        total_cost = sum(item.cost_cents for day in plan_days for item in day.items)

    return Plan(
        id=f"plan-{household.id}-{uuid4().hex[:8]}",
        household_id=household.id,
        days=plan_days,
        status="optimal" if status == cp_model.OPTIMAL else "feasible",
        total_cost_cents=total_cost,
        solve_ms=solve_ms,
        solver_version=getattr(cp_model, "__version__", "ortools"),
        grocery=grocery,
    )


def plan_one_day(
    catalog: Catalog,
    household_id: str,
    *,
    time_limit_s: float = 10.0,
    workers: int = 8,
    exclude_recipe_ids: frozenset[str] = frozenset(),
    preference_weights: Mapping[str, float] | None = None,
    preference_unit_cents: int = 50,
) -> Plan:
    """G1 behavior: one day, strict pantry stock, no purchase."""
    return _solve(
        catalog,
        household_id,
        days=1,
        allow_purchase=False,
        time_limit_s=time_limit_s,
        workers=workers,
        exclude_recipe_ids=exclude_recipe_ids,
        preference_weights=preference_weights,
        preference_unit_cents=preference_unit_cents,
    )


def plan_week(
    catalog: Catalog,
    household_id: str,
    *,
    time_limit_s: float = 8.0,
    workers: int = 1,
    fixed_days: dict[int, PlanDay] | None = None,
    exclude_recipe_ids: frozenset[str] = frozenset(),
    preference_weights: Mapping[str, float] | None = None,
    preference_unit_cents: int = 50,
) -> Plan:
    """G2 behavior: seven days, pantry + retail-pack purchasing."""
    return _solve(
        catalog,
        household_id,
        days=7,
        allow_purchase=True,
        time_limit_s=time_limit_s,
        workers=workers,
        fixed_days=fixed_days,
        exclude_recipe_ids=exclude_recipe_ids,
        preference_weights=preference_weights,
        preference_unit_cents=preference_unit_cents,
    )