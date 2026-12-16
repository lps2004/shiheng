"""Independent canteen report verifier.

Recomputes everything from the raw cyclic menu entries, the canteen recipes and
the food/price fixtures. It never reuses solver constraint code: every check is
direct arithmetic and comparison, so a solver bug cannot hide behind the same
formula.
"""

from __future__ import annotations

import math
from collections import defaultdict

from pydantic import BaseModel, ConfigDict, Field

from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    NUTRIENTS,
    CanteenViolation,
    CycleMenuDraft,
    CycleMenuEntry,
    DishSwap,
    MealType,
    PackagingRow,
)
from shiheng.catalog.models import Nutrients

_TOL = 1e-6


class CanteenVerification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    passed: bool
    violations: tuple[CanteenViolation, ...] = ()
    nutrition_checks: int = 0
    nutrition_passed: int = 0
    cost_checks: int = 0
    capacity_checks: int = 0
    total_cost_cents: int = 0
    total_cost_millicents: int = 0
    total_required_grams: dict[str, float] = Field(default_factory=dict)
    packaging: list[PackagingRow] = Field(default_factory=list)

    @property
    def consistency_rate(self) -> float:
        if self.nutrition_checks == 0:
            return 1.0
        return self.nutrition_passed / self.nutrition_checks


def _dish_nutrients(catalog: CanteenCatalog, recipe_id: str) -> Nutrients:
    """Recompute per-serving nutrition from food fixtures (no cached facts)."""
    recipe = catalog.recipes[recipe_id]
    total = Nutrients(
        energy_kcal=0,
        protein_g=0,
        fat_g=0,
        carbs_g=0,
        fiber_g=0,
        sodium_mg=0,
        calcium_mg=0,
        iron_mg=0,
        vitamin_c_mg=0,
    )
    for ingredient in recipe.ingredients:
        food = catalog.foods[ingredient.food_id]
        total = total + food.nutrients_for_grams(ingredient.grams)
    return total.scaled(1.0 / recipe.servings)


def _dish_cost_millicents(catalog: CanteenCatalog, recipe_id: str) -> int:
    """Per-serving dish cost in millicents (1/1000 cent), same unit as solver."""
    recipe = catalog.recipes[recipe_id]
    from decimal import Decimal

    total = Decimal("0")
    for ingredient in recipe.ingredients:
        price = catalog.prices[ingredient.food_id]
        total += price.price_per_kg_cny * Decimal(str(ingredient.grams / 1000.0))
    per_serving = total / Decimal(recipe.servings)
    return int((per_serving * Decimal(100_000)).to_integral_value())


def verify_cycle_menu(
    catalog: CanteenCatalog,
    draft: CycleMenuDraft,
    *,
    dish_swaps: tuple[DishSwap, ...] = (),
) -> CanteenVerification:
    violations: list[CanteenViolation] = []

    def add(code: str, message: str, *, day: int | None = None, meal: MealType | None = None) -> None:
        violations.append(CanteenViolation(code=code, message=message, day=day, meal=meal))

    canteen = catalog.canteen
    days = canteen.days
    if draft.days != days:
        add("INCOMPLETE_DAYS", f"draft has {draft.days} days, expected {days}")
    for day in range(1, days + 1):
        for meal in canteen.meals:
            if not any(e.day == day and e.meal == meal for e in draft.entries):
                add("INCOMPLETE_MEAL", f"missing meal {meal} on day {day}", day=day, meal=meal)

    # Each entry must reference a known, meal-appropriate dish with exact servings.
    seen: set[tuple[int, str, str]] = set()
    by_day_meal: dict[tuple[int, MealType], list[CycleMenuEntry]] = defaultdict(list)
    for entry in draft.entries:
        if entry.day < 1 or entry.day > days:
            add("DAY_OUT_OF_RANGE", f"day {entry.day} outside 1..{days}", day=entry.day)
            continue
        dish = catalog.dishes.get(entry.dish_id)
        if dish is None:
            add("UNKNOWN_DISH", f"unknown dish {entry.dish_id}", day=entry.day, meal=entry.meal)
            continue
        if entry.meal not in dish.meal_types:
            add("DISH_WRONG_MEAL", f"{entry.dish_id} not allowed for {entry.meal}", day=entry.day, meal=entry.meal)
        recipe = catalog.recipes[dish.recipe_id]
        if entry.slot != recipe.slot:
            add("SLOT_MISMATCH", f"{entry.dish_id} slot {entry.slot} != {recipe.slot}", day=entry.day, meal=entry.meal)
        if entry.servings != canteen.diner_count:
            add("SERVINGS_MISMATCH", f"{entry.dish_id} servings {entry.servings} != {canteen.diner_count}", day=entry.day, meal=entry.meal)
        key = (entry.day, entry.meal, entry.dish_id)
        if key in seen:
            add("DUPLICATE_DISH", f"{entry.dish_id} duplicated in one meal", day=entry.day, meal=entry.meal)
        seen.add(key)
        by_day_meal[(entry.day, entry.meal)].append(entry)

    # Meal rules
    for (day, meal), entries in by_day_meal.items():
        rule = canteen.rule(meal)
        if len(entries) < rule.min_dishes or len(entries) > rule.max_dishes:
            add(
                "MEAL_DISH_COUNT",
                f"{len(entries)} dishes outside [{rule.min_dishes}, {rule.max_dishes}]",
                day=day,
                meal=meal,
            )
        slot_counts: dict[str, int] = defaultdict(int)
        for entry in entries:
            dish = catalog.dishes.get(entry.dish_id)
            if dish is not None:
                slot_counts[catalog.recipes[dish.recipe_id].slot] += 1
        for slot, required in rule.required_slots.items():
            if slot_counts.get(slot, 0) < required:
                add("MEAL_REQUIRED_SLOT", f"slot {slot} has {slot_counts.get(slot, 0)} < {required}", day=day, meal=meal)

    # Nutrition windows + cost per meal
    nutrition_checks = 0
    nutrition_passed = 0
    cost_checks = 0
    total_cost_millicents = 0
    capacity_checks = 0
    for day in range(1, days + 1):
        for meal in canteen.meals:
            entries = by_day_meal.get((day, meal), [])
            totals: dict[str, float] = {n: 0.0 for n in NUTRIENTS}
            meal_cost_millicents = 0
            for entry in entries:
                dish = catalog.dishes.get(entry.dish_id)
                if dish is None:
                    continue
                nutrients = _dish_nutrients(catalog, dish.recipe_id)
                for n in NUTRIENTS:
                    totals[n] += getattr(nutrients, n)
                meal_cost_millicents += _dish_cost_millicents(catalog, dish.recipe_id)
            for std in catalog.standards_for(meal):
                nutrition_checks += 1
                value = totals[std.nutrient]
                if std.contains(value):
                    nutrition_passed += 1
                else:
                    add(
                        "NUTRITION_OUT_OF_WINDOW",
                        f"{std.nutrient} {value:.2f} outside [{std.min_value}, {std.max_value}]",
                        day=day,
                        meal=meal,
                    )
            cost_checks += 1
            per_diner_budget_millicents = int(canteen.budget_per_meal_cny[meal] * 100_000)
            if meal_cost_millicents > per_diner_budget_millicents:
                add(
                    "MEAL_BUDGET_EXCEEDED",
                    f"per-diner meal cost {meal_cost_millicents} > {per_diner_budget_millicents} millicents",
                    day=day,
                    meal=meal,
                )
            total_cost_millicents += meal_cost_millicents * canteen.diner_count

            cap = catalog.capacity(meal)
            capacity_checks += 1
            servings = len(entries) * canteen.diner_count
            if servings > cap.max_servings:
                add(
                    "CAPACITY_EXCEEDED",
                    f"servings {servings} > capacity {cap.max_servings}",
                    day=day,
                    meal=meal,
                )
            labor = 0
            for entry in entries:
                dish = catalog.dishes.get(entry.dish_id)
                if dish is None:
                    continue
                batches = math.ceil(entry.servings / dish.batch_yield_servings)
                labor += batches * catalog.recipes[dish.recipe_id].time_minutes
            if labor > cap.labor_minutes:
                add(
                    "LABOR_EXCEEDED",
                    f"labor {labor} min > capacity {cap.labor_minutes} min",
                    day=day,
                    meal=meal,
                )

    if total_cost_millicents > canteen.total_budget_cents * 1000:
        add(
            "TOTAL_BUDGET_EXCEEDED",
            f"total cost {total_cost_millicents} millicents > {canteen.total_budget_cents * 1000}",
        )

    # Repetition per 7-day week
    weeks = (days + 6) // 7
    for week in range(weeks):
        first = week * 7 + 1
        last = min(days, first + 6)
        counts: dict[str, int] = defaultdict(int)
        for entry in draft.entries:
            if first <= entry.day <= last:
                counts[entry.dish_id] += 1
        for dish_id, count in counts.items():
            if count > canteen.max_dish_per_week:
                add(
                    "DISH_REPEAT_EXCEEDED",
                    f"{dish_id} appears {count} times in week {week + 1} (max {canteen.max_dish_per_week})",
                    day=first,
                )

    # Cuisine streak: same pure cuisine for > max_cuisine_streak_days in a row
    for meal in canteen.meals:
        for cuisine in ("chinese", "western"):
            streak = 0
            for day in range(1, days + 1):
                entries = by_day_meal.get((day, meal), [])
                cuisines = {
                    catalog.recipes[catalog.dishes[e.dish_id].recipe_id].cuisine
                    for e in entries
                    if e.dish_id in catalog.dishes
                }
                pure = cuisines == {cuisine}
                streak = streak + 1 if pure else 0
                if streak > canteen.max_cuisine_streak_days:
                    add(
                        "CUISINE_STREAK_EXCEEDED",
                        f"{meal} all-{cuisine} for {streak} consecutive days",
                        day=day,
                        meal=meal,
                    )

    # Explicit dish swaps requested for this recalculation (FR-C-12): the
    # replacement must be present and the original absent at the exact slot.
    for swap in dish_swaps:
        day_meal_ids = [
            entry.dish_id for entry in by_day_meal.get((swap.day, swap.meal), [])
        ]
        if swap.to_dish_id not in day_meal_ids:
            add(
                "DISH_SWAP_NOT_APPLIED",
                f"expected replacement dish {swap.to_dish_id} on day {swap.day} {swap.meal}",
                day=swap.day,
                meal=swap.meal,
            )
        if swap.from_dish_id in day_meal_ids:
            add(
                "DISH_SWAP_NOT_APPLIED",
                f"original dish {swap.from_dish_id} still present on day {swap.day} {swap.meal}",
                day=swap.day,
                meal=swap.meal,
            )

    # Packaging + food usage
    required_grams: dict[str, float] = defaultdict(float)
    for entry in draft.entries:
        dish = catalog.dishes.get(entry.dish_id)
        if dish is None:
            continue
        recipe = catalog.recipes[dish.recipe_id]
        factor = entry.servings / recipe.servings
        for ingredient in recipe.ingredients:
            required_grams[ingredient.food_id] += ingredient.grams * factor
    packaging: list[PackagingRow] = []
    for food_id, grams in sorted(required_grams.items()):
        price = catalog.prices[food_id]
        packs = math.ceil(grams / price.package_grams - _TOL)
        purchase_g = packs * price.package_grams
        waste_g = max(0.0, purchase_g - grams)
        packaging.append(
            PackagingRow(
                food_id=food_id,
                name=catalog.foods[food_id].name,
                required_g=round(grams, 3),
                pack_size_g=price.package_grams,
                packs=packs,
                purchase_g=round(purchase_g, 3),
                waste_g=round(waste_g, 3),
                pack_price_cents=price.pack_price_cents,
                cost_cents=packs * price.pack_price_cents,
            )
        )

    return CanteenVerification(
        passed=not violations,
        violations=tuple(violations),
        nutrition_checks=nutrition_checks,
        nutrition_passed=nutrition_passed,
        cost_checks=cost_checks,
        capacity_checks=capacity_checks,
        total_cost_cents=round(total_cost_millicents / 1000),
        total_cost_millicents=total_cost_millicents,
        total_required_grams={k: round(v, 3) for k, v in required_grams.items()},
        packaging=packaging,
    )