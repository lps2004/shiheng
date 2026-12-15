"""Independent plan verifier.

The verifier deliberately recomputes everything from the catalog instead of
trusting the solver. G1 checks strict pantry stock. G2 additionally checks the
grocery list: required grams, pack rounding, purchase cost, and total budget.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pydantic import BaseModel, ConfigDict

from shiheng.catalog.repository import Catalog
from shiheng.nutrition.calculator import targets_for_household
from shiheng.planning.candidates import diet_allows
from shiheng.planning.models import (
    MEALS,
    SLOTS,
    GroceryList,
    Plan,
    PlanItem,
)
from shiheng.shared.errors import Violation

# Must match the solver's 0.1 g integer grid. The verifier rounds each
# ingredient contribution before summing so grocery coverage is checked on the
# same arithmetic the pack constraint used.
_GRAM_SCALE = 10


class VerificationReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    plan_id: str
    household_id: str
    passed: bool
    violations: tuple[Violation, ...] = ()

    def codes(self) -> set[str]:
        return {violation.code for violation in self.violations}


def _add(violations: list[Violation], code: str, message: str, **kwargs: Any) -> None:
    violations.append(Violation(code=code, message=message, **kwargs))


def _nutrition(
    catalog: Catalog,
    household_id: str,
    items: list[PlanItem],
) -> dict[str, dict[str, float]]:
    household = catalog.household(household_id)
    targets = targets_for_household(household)
    totals: dict[str, dict[str, float]] = {}
    for member_id, member_target in targets.items():
        factor = member_target.portion_factor
        values = {
            "energy_kcal": 0.0,
            "protein_g": 0.0,
            "fat_g": 0.0,
            "carbs_g": 0.0,
            "sodium_mg": 0.0,
            "calcium_mg": 0.0,
            "iron_mg": 0.0,
            "vitamin_c_mg": 0.0,
        }
        for item in items:
            if item.recipe_id not in catalog.recipes:
                continue
            snapshot = catalog.recipe_nutrients_per_serving(item.recipe_id)
            values["energy_kcal"] += snapshot.energy_kcal * factor
            values["protein_g"] += snapshot.protein_g * factor
            values["fat_g"] += snapshot.fat_g * factor
            values["carbs_g"] += snapshot.carbs_g * factor
            values["sodium_mg"] += snapshot.sodium_mg * factor
            values["calcium_mg"] += snapshot.calcium_mg * factor
            values["iron_mg"] += snapshot.iron_mg * factor
            values["vitamin_c_mg"] += snapshot.vitamin_c_mg * factor
        totals[member_id] = values
    return totals


def _used_grams(catalog: Catalog, items: list[PlanItem]) -> dict[str, float]:
    used: dict[str, float] = defaultdict(float)
    for item in items:
        if item.recipe_id not in catalog.recipes:
            continue
        recipe = catalog.recipe(item.recipe_id)
        factor = item.servings / recipe.servings
        for ingredient in recipe.ingredients:
            used[ingredient.food_id] += (
                round(ingredient.grams * factor * _GRAM_SCALE) / _GRAM_SCALE
            )
    return dict(used)


def _check_nutrition(
    catalog: Catalog,
    household_id: str,
    day_items: list[PlanItem],
    violations: list[Violation],
) -> None:
    household = catalog.household(household_id)
    totals = _nutrition(catalog, household_id, day_items)
    targets = targets_for_household(household)
    for member_id, values in totals.items():
        target = targets[member_id].target
        checks = [
            ("ENERGY_LOW", "energy_kcal", target.energy_min_kcal, None),
            ("ENERGY_HIGH", "energy_kcal", None, target.energy_max_kcal),
            ("PROTEIN_LOW", "protein_g", target.protein_min_g, None),
            ("FAT_LOW", "fat_g", target.fat_min_g, None),
            ("FAT_HIGH", "fat_g", None, target.fat_max_g),
            ("CARBS_LOW", "carbs_g", target.carbs_min_g, None),
            ("CARBS_HIGH", "carbs_g", None, target.carbs_max_g),
            ("SODIUM_HIGH", "sodium_mg", None, target.sodium_max_mg),
            ("CALCIUM_LOW", "calcium_mg", target.calcium_min_mg, None),
            ("IRON_LOW", "iron_mg", target.iron_min_mg, None),
            ("VITAMIN_C_LOW", "vitamin_c_mg", target.vitamin_c_min_mg, None),
        ]
        for code, nutrient, low, high in checks:
            actual = values[nutrient]
            if low is not None and actual + 1e-6 < low:
                _add(
                    violations,
                    code,
                    f"{nutrient} {actual:.2f} < {low:.2f}",
                    member_id=member_id,
                    limit=low,
                    actual=actual,
                )
            if high is not None and actual - 1e-6 > high:
                _add(
                    violations,
                    code,
                    f"{nutrient} {actual:.2f} > {high:.2f}",
                    member_id=member_id,
                    limit=high,
                    actual=actual,
                )


def _check_grocery(
    catalog: Catalog,
    plan: Plan,
    grocery: GroceryList,
    used: dict[str, float],
    violations: list[Violation],
) -> None:
    by_food = {item.food_id: item for item in grocery.items}
    if len(by_food) != len(grocery.items):
        _add(violations, "GROCERY_DUPLICATE", "grocery list has duplicate food rows")

    for food_id, item in by_food.items():
        if food_id not in catalog.foods:
            _add(
                violations,
                "GROCERY_UNKNOWN_FOOD",
                f"grocery references unknown food {food_id}",
                food_id=food_id,
            )
            continue
        used_g = used.get(food_id, 0.0)
        if food_id not in used and item.required_g > 1e-6:
            _add(
                violations,
                "GROCERY_EXTRA",
                f"grocery has {item.required_g:.1f}g {food_id} not used by the plan",
                food_id=food_id,
            )
        if abs(item.required_g - used_g) > 1e-3:
            _add(
                violations,
                "GROCERY_REQUIRED_MISMATCH",
                f"grocery required {item.required_g:.1f}g != plan usage {used_g:.1f}g",
                food_id=food_id,
                limit=item.required_g,
                actual=used_g,
            )
        purchased = item.pack_count * item.pack_size_g
        if abs(item.purchase_g - purchased) > 1e-3:
            _add(
                violations,
                "PACK_MISMATCH",
                f"purchase {item.purchase_g:.1f}g != packs {item.pack_count} x {item.pack_size_g:.1f}g",
                food_id=food_id,
                limit=purchased,
                actual=item.purchase_g,
            )
        # Recipe quantities are solved on a 0.1 g grid; allow half a grid step
        # for float recomputation. A real shortage (whole grams) still fails.
        if used_g > item.stock_g + item.purchase_g + 0.05:
            _add(
                violations,
                "GROCERY_PURCHASE_SHORT",
                f"used {used_g:.1f}g > stock {item.stock_g:.1f}g + purchase {item.purchase_g:.1f}g",
                food_id=food_id,
                limit=item.stock_g + item.purchase_g,
                actual=used_g,
            )
        expected_stock_used = min(item.stock_g, item.required_g)
        expected_stock_left = max(0.0, item.stock_g - expected_stock_used)
        if abs(item.stock_used_g - expected_stock_used) > 0.01:
            _add(
                violations,
                "STOCK_USE_MISMATCH",
                f"stock used {item.stock_used_g:.1f}g != {expected_stock_used:.1f}g",
                food_id=food_id,
                limit=expected_stock_used,
                actual=item.stock_used_g,
            )
        if abs(item.stock_left_g - expected_stock_left) > 0.01:
            _add(
                violations,
                "STOCK_LEFT_MISMATCH",
                f"stock left {item.stock_left_g:.1f}g != {expected_stock_left:.1f}g",
                food_id=food_id,
                limit=expected_stock_left,
                actual=item.stock_left_g,
            )
        if item.inventory_uses:
            use_sum = sum(use.grams for use in item.inventory_uses)
            if abs(use_sum - item.stock_used_g) > 0.01:
                _add(
                    violations,
                    "INVENTORY_USE_MISMATCH",
                    f"lot uses {use_sum:.1f}g != stock used {item.stock_used_g:.1f}g",
                    food_id=food_id,
                    limit=item.stock_used_g,
                    actual=use_sum,
                )
            expiries = [use.expires_in_days for use in item.inventory_uses]
            if expiries != sorted(expiries):
                _add(
                    violations,
                    "FEFO_ORDER",
                    "inventory uses are not sorted by expiry",
                    food_id=food_id,
                )
        expected_cost = item.pack_count * item.pack_price_cents
        if item.cost_cents != expected_cost:
            _add(
                violations,
                "PACK_COST_MISMATCH",
                f"cost {item.cost_cents} != packs {item.pack_count} x {item.pack_price_cents}",
                food_id=food_id,
                limit=float(expected_cost),
                actual=float(item.cost_cents),
            )
        expected_waste = max(0.0, item.purchase_g - max(0.0, item.required_g - item.stock_g))
        if abs(item.waste_g - expected_waste) > 0.01:
            _add(
                violations,
                "WASTE_MISMATCH",
                f"waste {item.waste_g:.1f}g != {expected_waste:.1f}g",
                food_id=food_id,
                limit=expected_waste,
                actual=item.waste_g,
            )

    for food_id in used:
        if food_id not in by_food:
            _add(
                violations,
                "GROCERY_MISSING",
                f"plan uses {food_id} but grocery list has no row",
                food_id=food_id,
            )

    total = sum(item.cost_cents for item in grocery.items)
    if total != grocery.total_cost_cents:
        _add(
            violations,
            "GROCERY_TOTAL_MISMATCH",
            f"grocery total {grocery.total_cost_cents} != sum {total}",
            limit=float(total),
            actual=float(grocery.total_cost_cents),
        )
    limit = grocery.budget_cents * 103 // 100
    if total > limit:
        _add(
            violations,
            "GROCERY_BUDGET",
            f"grocery total {total} > budget+tolerance {limit}",
            limit=float(limit),
            actual=float(total),
        )
    expected_within = total <= limit
    if grocery.within_budget != expected_within:
        _add(
            violations,
            "GROCERY_BUDGET_FLAG",
            f"within_budget={grocery.within_budget} but recomputed {expected_within}",
        )
    if plan.total_cost_cents != total:
        _add(
            violations,
            "TOTAL_COST_MISMATCH",
            f"plan total {plan.total_cost_cents} != grocery total {total}",
            limit=float(total),
            actual=float(plan.total_cost_cents),
        )


def verify_plan(catalog: Catalog, plan: Plan) -> VerificationReport:
    violations: list[Violation] = []
    try:
        household = catalog.household(plan.household_id)
    except Exception:
        _add(violations, "UNKNOWN_HOUSEHOLD", f"unknown household {plan.household_id}")
        return VerificationReport(
            plan_id=plan.id,
            household_id=plan.household_id,
            passed=False,
            violations=tuple(violations),
        )

    if len(plan.days) not in (1, 7):
        _add(violations, "DAY_COUNT", "plan must contain either 1 or 7 days")

    all_items: list[PlanItem] = []
    for day in plan.days:
        all_items.extend(day.items)
        seen: set[tuple[str, str]] = set()
        for item in day.items:
            slot_key = (item.meal, item.slot)
            if slot_key in seen:
                _add(
                    violations,
                    "DUPLICATE_SLOT",
                    f"duplicate item for {item.meal}:{item.slot}",
                    recipe_id=item.recipe_id,
                )
            seen.add(slot_key)
            if item.meal not in MEALS or item.slot not in SLOTS:
                _add(violations, "BAD_SLOT", f"bad meal/slot {item.meal}:{item.slot}")
                continue
            try:
                recipe = catalog.recipe(item.recipe_id)
            except Exception:
                _add(violations, "UNKNOWN_RECIPE", f"unknown recipe {item.recipe_id}")
                continue
            if recipe.slot != item.slot:
                _add(
                    violations,
                    "SLOT_MISMATCH",
                    f"recipe {recipe.id} is {recipe.slot}, item says {item.slot}",
                    recipe_id=recipe.id,
                )
            if item.servings <= 0:
                _add(
                    violations,
                    "BAD_PORTION",
                    "servings must be positive",
                    recipe_id=recipe.id,
                )
            if not recipe.equipment.issubset(household.equipment):
                _add(
                    violations,
                    "EQUIPMENT_MISSING",
                    f"missing equipment {sorted(recipe.equipment - household.equipment)}",
                    recipe_id=recipe.id,
                )
            if recipe.time_minutes > household.max_cook_minutes:
                _add(
                    violations,
                    "TIME_LIMIT",
                    f"recipe takes {recipe.time_minutes} > {household.max_cook_minutes}",
                    recipe_id=recipe.id,
                )
            expected_cost = catalog.recipe_cost_cents(recipe.id, item.servings)
            if expected_cost != item.cost_cents:
                _add(
                    violations,
                    "COST_MISMATCH",
                    f"item cost {item.cost_cents} != recomputed {expected_cost}",
                    recipe_id=recipe.id,
                )
            for member in household.members:
                allergens = recipe.allergens(catalog.foods)
                if member.allergies & allergens:
                    _add(
                        violations,
                        "ALLERGEN",
                        f"member {member.id} allergic to {sorted(member.allergies & allergens)}",
                        member_id=member.id,
                        recipe_id=recipe.id,
                    )
                if not diet_allows(recipe, member.diet_pattern):
                    _add(
                        violations,
                        "DIET",
                        f"recipe {recipe.id} not allowed for {member.diet_pattern}",
                        member_id=member.id,
                        recipe_id=recipe.id,
                    )

        for meal in MEALS:
            for slot in SLOTS:
                if day.item(meal, slot) is None:
                    _add(violations, "MISSING_SLOT", f"missing {meal}:{slot}")

        _check_nutrition(catalog, household.id, day.items, violations)

    used = _used_grams(catalog, all_items)

    if plan.grocery is None:
        available = household.available_grams(catalog.foods)
        for food_id, grams in used.items():
            if grams > available.get(food_id, 0.0) + 1e-6:
                _add(
                    violations,
                    "INVENTORY",
                    f"used {grams:.1f}g {food_id} > available {available.get(food_id, 0.0):.1f}g",
                    food_id=food_id,
                    limit=available.get(food_id, 0.0),
                    actual=grams,
                )

        total_cost = sum(item.cost_cents for item in all_items)
        if total_cost != plan.total_cost_cents:
            _add(
                violations,
                "TOTAL_COST_MISMATCH",
                f"plan total {plan.total_cost_cents} != sum {total_cost}",
                limit=float(total_cost),
                actual=float(plan.total_cost_cents),
            )
        if total_cost > household.daily_budget_cents:
            _add(
                violations,
                "BUDGET",
                f"cost {total_cost} > daily budget {household.daily_budget_cents}",
                limit=float(household.daily_budget_cents),
                actual=float(total_cost),
            )
    else:
        _check_grocery(catalog, plan, plan.grocery, used, violations)

    expected_units = sum(
        targets_for_household(household)[member.id].portion_factor
        for member in household.members
    )
    for item in all_items:
        if abs(item.servings - expected_units) > 1e-6:
            _add(
                violations,
                "PORTION_MISMATCH",
                f"servings {item.servings} != household units {expected_units}",
                recipe_id=item.recipe_id,
            )

    return VerificationReport(
        plan_id=plan.id,
        household_id=plan.household_id,
        passed=not violations,
        violations=tuple(violations),
    )