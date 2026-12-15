"""Independent plan verifier.

This module deliberately recomputes everything from the catalog instead of
trusting the solver's plan object. It is the G1 safety net for allergens,
nutrition, budget, inventory, portions, and cost consistency.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pydantic import BaseModel, ConfigDict

from shiheng.catalog.repository import Catalog
from shiheng.nutrition.calculator import targets_for_household
from shiheng.planning.candidates import diet_allows
from shiheng.planning.models import MEALS, SLOTS, Plan, PlanItem
from shiheng.shared.errors import Violation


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

    if len(plan.days) != 1:
        _add(violations, "DAY_COUNT", "G1 verifier expects exactly one day")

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
                _add(violations, "BAD_PORTION", "servings must be positive", recipe_id=recipe.id)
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
                if member.allergies & recipe.allergens(catalog.foods):
                    _add(
                        violations,
                        "ALLERGEN",
                        f"member {member.id} allergic to {sorted(member.allergies & recipe.allergens(catalog.foods))}",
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

    # Inventory: strict G1 model.
    available = household.available_grams(catalog.foods)
    used: dict[str, float] = defaultdict(float)
    for item in all_items:
        if item.recipe_id not in catalog.recipes:
            continue
        recipe = catalog.recipe(item.recipe_id)
        factor = item.servings / recipe.servings
        for ingredient in recipe.ingredients:
            used[ingredient.food_id] += ingredient.grams * factor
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

    # Portion consistency: G1 fixes each dish to household portion units.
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

    # Nutrition: recomputed for every member.
    totals = _nutrition(catalog, household.id, all_items)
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

    return VerificationReport(
        plan_id=plan.id,
        household_id=plan.household_id,
        passed=not violations,
        violations=tuple(violations),
    )