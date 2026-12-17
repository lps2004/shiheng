"""Deterministic rule-based cyclic baseline for FR-C-14 / FR-E-12.

This module builds a *fair* comparison baseline without invoking CP-SAT and
without optimizing cost.  It applies a fixed, reproducible rule on the exact
same canteen catalog and constraints as the solver:

1. For each meal, enumerate dish combinations with exactly the meal's minimum
   dish count from dishes allowed for that meal and kitchen equipment.  A
   combination is kept only when it satisfies the meal's required slots,
   per-diner meal budget, capacity, labor minutes and every per-meal nutrient
   window.
2. The feasible combinations are ordered lexicographically by sorted dish id.
   For day ``d`` in a cyclic 7-day template, start the scan at index
   ``((d - 1) * rotation_base) % len(combinations)`` and take the first
   combination that keeps each dish at most ``max_dish_per_week`` times in the
   week, does not extend a pure-cuisine streak beyond
   ``max_cuisine_streak_days``, and keeps the projected full-cycle cost within
   ``total_budget_cny``.
3. Repeat the 7-day template to cover the canteen cycle.  No objective value
   is minimized and no solver is imported here.

The baseline is a synthetic rule menu for fixture experiments (a common
"7-day cyclic template" catering rule), not a real canteen's historical menu.
Its nutrition compliance and cost are proven independently by
``shiheng.canteen.verifier`` when compared.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime
from itertools import combinations

from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    NUTRIENTS,
    CycleMenuDraft,
    CycleMenuEntry,
    DishFacts,
    MealType,
)
from shiheng.shared.errors import ValidationError

BASELINE_SOLVER = "rule-cyclic-7day-v1"
BASELINE_TEMPLATE_DAYS = 7
BASELINE_DESCRIPTION = (
    "Deterministic 7-day cyclic rule menu: minimum-dish nutrition-feasible meal "
    "combinations rotated by a fixed stride, repeated across the canteen cycle; "
    "no CP-SAT and no cost objective."
)

# Tried in order if a cyclic template violates wrap-around cuisine streak rules.
_ROTATION_BASES: tuple[int, ...] = (37, 41, 43, 47, 53)


def _per_diner_meal_budget_millicents(catalog: CanteenCatalog, meal: MealType) -> int:
    # Same unit and truncation as the independent verifier (1/1000 cent).
    return int(catalog.canteen.budget_per_meal_cny[meal] * 100_000)


def _combo_is_feasible(
    catalog: CanteenCatalog,
    facts: dict[str, DishFacts],
    meal: MealType,
    combo: tuple[str, ...],
) -> bool:
    canteen = catalog.canteen
    rule = canteen.rule(meal)
    slot_counts: Counter[str] = Counter()
    for dish_id in combo:
        slot_counts[facts[dish_id].slot] += 1
    if any(slot_counts.get(slot, 0) < required for slot, required in rule.required_slots.items()):
        return False

    capacity = catalog.capacity(meal)
    if len(combo) * canteen.diner_count > capacity.max_servings:
        return False
    labor_minutes = sum(
        facts[dish_id].batches_required * facts[dish_id].time_minutes for dish_id in combo
    )
    if labor_minutes > capacity.labor_minutes:
        return False
    meal_cost = sum(facts[dish_id].cost_millicents for dish_id in combo)
    if meal_cost > _per_diner_meal_budget_millicents(catalog, meal):
        return False

    totals = {
        nutrient: sum(
            getattr(facts[dish_id].nutrition_per_serving, nutrient) for dish_id in combo
        )
        for nutrient in NUTRIENTS
    }
    return all(
        standard.contains(totals[standard.nutrient])
        for standard in catalog.standards_for(meal)
    )


def _feasible_meal_combinations(
    catalog: CanteenCatalog,
    facts: dict[str, DishFacts],
    meal: MealType,
) -> list[tuple[str, ...]]:
    rule = catalog.canteen.rule(meal)
    allowed_equipment = set(catalog.capacity(meal).equipment)
    dish_ids = sorted(
        dish_id
        for dish_id, dish_fact in facts.items()
        if meal in dish_fact.dish.meal_types
        and set(dish_fact.equipment) <= allowed_equipment
    )
    combos = [
        combo
        for combo in combinations(dish_ids, rule.min_dishes)
        if _combo_is_feasible(catalog, facts, meal, combo)
    ]
    return combos


def _is_pure_cuisine(combo: tuple[str, ...], facts: dict[str, DishFacts], cuisine: str) -> bool:
    return all(facts[dish_id].cuisine == cuisine for dish_id in combo)


def _seed_pattern_streak_ok(
    days: list[dict[MealType, tuple[str, ...]]],
    facts: dict[str, DishFacts],
    meal: MealType,
    cuisine: str,
    max_streak: int,
) -> bool:
    streak = 0
    for day in reversed(days):
        if _is_pure_cuisine(day[meal], facts, cuisine):
            streak += 1
        else:
            break
    return streak < max_streak


def _full_cycle_streaks_ok(
    template: list[dict[MealType, tuple[str, ...]]],
    total_days: int,
    facts: dict[str, DishFacts],
    meal: MealType,
    max_streak: int,
) -> bool:
    for cuisine in ("chinese", "western"):
        streak = 0
        for day_index in range(total_days):
            day = template[day_index % len(template)]
            if _is_pure_cuisine(day[meal], facts, cuisine):
                streak += 1
                if streak > max_streak:
                    return False
            else:
                streak = 0
    return True


def _build_template(
    catalog: CanteenCatalog,
    facts: dict[str, DishFacts],
    meal_pools: dict[MealType, list[tuple[str, ...]]],
    rotation_base: int,
) -> list[dict[MealType, tuple[str, ...]]] | None:
    canteen = catalog.canteen
    template_days = min(BASELINE_TEMPLATE_DAYS, canteen.days)
    full_cycles, remainder = divmod(canteen.days, template_days)
    total_budget_millicents = canteen.total_budget_cents * 1000

    counts: Counter[str] = Counter()
    template: list[dict[MealType, tuple[str, ...]]] = []
    projected_millicents = 0

    for day in range(1, template_days + 1):
        repeat_weight = full_cycles + (1 if day <= remainder else 0)
        chosen_day: dict[MealType, tuple[str, ...]] = {}
        for meal in canteen.meals:
            combos = meal_pools[meal]
            shift = ((day - 1) * rotation_base) % len(combos)
            ordered = combos[shift:] + combos[:shift]
            chosen: tuple[str, ...] | None = None
            for combo in ordered:
                if any(
                    counts[dish_id] + 1 > canteen.max_dish_per_week
                    for dish_id in combo
                ):
                    continue
                if any(
                    _is_pure_cuisine(combo, facts, cuisine)
                    and not _seed_pattern_streak_ok(
                        template,
                        facts,
                        meal,
                        cuisine,
                        canteen.max_cuisine_streak_days,
                    )
                    for cuisine in ("chinese", "western")
                ):
                    continue
                combo_millicents = (
                    sum(facts[dish_id].cost_millicents for dish_id in combo)
                    * canteen.diner_count
                )
                if (
                    projected_millicents + combo_millicents * repeat_weight
                    > total_budget_millicents
                ):
                    continue
                chosen = combo
                break
            if chosen is None:
                return None
            counts.update(chosen)
            projected_millicents += (
                sum(facts[dish_id].cost_millicents for dish_id in chosen)
                * canteen.diner_count
                * repeat_weight
            )
            chosen_day[meal] = chosen
        template.append(chosen_day)

    if any(
        not _full_cycle_streaks_ok(
            template,
            canteen.days,
            facts,
            meal,
            canteen.max_cuisine_streak_days,
        )
        for meal in canteen.meals
    ):
        return None
    return template


def build_rule_baseline_draft(catalog: CanteenCatalog) -> CycleMenuDraft:
    """Construct the deterministic rule-based cyclic baseline menu.

    The returned draft is pure domain data: it is not persisted by this
    function.  It uses the catalog's full cycle, meal rules, budgets, nutrient
    standards, capacity, labor, equipment, weekly repetition and cuisine
    streak constraints.  Raises :class:`ValidationError` if the fixture cannot
    support a feasible rule template.
    """
    canteen = catalog.canteen
    facts = catalog.facts()
    meal_pools: dict[MealType, list[tuple[str, ...]]] = {}
    for meal in canteen.meals:
        pool = _feasible_meal_combinations(catalog, facts, meal)
        if not pool:
            raise ValidationError(
                f"rule baseline: no nutrition-feasible meal combination for {meal}"
            )
        meal_pools[meal] = pool

    template: list[dict[MealType, tuple[str, ...]]] | None = None
    for rotation_base in _ROTATION_BASES:
        template = _build_template(catalog, facts, meal_pools, rotation_base)
        if template is not None:
            break
    if template is None:
        raise ValidationError(
            "rule baseline could not satisfy repetition/cuisine/budget constraints "
            "with the deterministic rotation rule"
        )

    entries: list[CycleMenuEntry] = []
    for day in range(1, canteen.days + 1):
        day_pattern = template[(day - 1) % len(template)]
        for meal in canteen.meals:
            for dish_id in day_pattern[meal]:
                entries.append(
                    CycleMenuEntry(
                        day=day,
                        meal=meal,
                        slot=facts[dish_id].slot,
                        dish_id=dish_id,
                        servings=canteen.diner_count,
                    )
                )
    total_millicents = sum(
        facts[entry.dish_id].cost_millicents * entry.servings for entry in entries
    )
    return CycleMenuDraft(
        id=f"cmenu-rule-baseline-{canteen.id}",
        canteen_id=canteen.id,
        start_date=date(2026, 1, 1),
        days=canteen.days,
        entries=tuple(entries),
        status="feasible",
        solve_ms=0,
        solver=BASELINE_SOLVER,
        solver_version="fixture",
        objective_millicents=total_millicents,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )