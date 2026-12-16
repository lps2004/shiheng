"""CP-SAT solver for the canteen (B) 28-day cycle menu.

Hard constraints (all per-day / per-meal unless noted):

- meal rules: required slot counts per meal, total dishes within [min, max];
- nutrition: per-diner per-meal nutrient windows from ``standards.json``;
- cost: per-meal per-diner cost ≤ meal budget; 28-day total ≤ total budget;
- repetition: each dish appears at most ``max_dish_per_week`` times per 7-day week;
- cuisine streak: no meal is "all chinese" or "all western" for more than
  ``max_cuisine_streak_days`` consecutive days;
- capacity: servings per meal and per-meal labor minutes (batches x time);
- equipment: a dish is only a candidate if its equipment ⊆ kitchen equipment.

The model is deterministic for a fixed ``seed`` / ``workers=1``.
"""

from __future__ import annotations

import math
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from ortools.sat.python import cp_model

from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    NUTRIENTS,
    CycleMenuDraft,
    CycleMenuEntry,
    DishFacts,
    DishSwap,
)
from shiheng.shared.errors import InfeasibleError, Violation

_NUTRIENT_PRECISION = 100  # 2 decimals
_EPS = 0.05  # guard band (in nutrient units) against float recomputation

RELAXABLE_GROUPS: tuple[str, ...] = (
    "nutrition",
    "cost",
    "repetition",
    "cuisine",
    "capacity",
    "labor",
)


@dataclass(frozen=True)
class SolveResult:
    draft: CycleMenuDraft
    wall_ms: int
    constraint_groups: tuple[str, ...]


def _dish_allowed_for_meal(catalog: CanteenCatalog, facts: DishFacts, meal: str) -> bool:
    cap = catalog.capacity(meal)
    return set(facts.equipment) <= set(cap.equipment)


def solve_cycle_menu(
    catalog: CanteenCatalog,
    *,
    days: int | None = None,
    time_limit_s: float = 45.0,
    workers: int = 8,
    seed: int = 20261216,
    relax: frozenset[str] = frozenset(),
    start_date: Any = None,
    stop_after_first_solution: bool = False,
    objective: bool = True,
    dish_swaps: tuple[DishSwap, ...] = (),
) -> SolveResult:
    facts = catalog.facts()
    canteen = catalog.canteen
    use_days = days if days is not None else canteen.days
    meals = tuple(canteen.meals)

    model = cp_model.CpModel()
    x: dict[tuple[int, str, str], cp_model.IntVar] = {}
    options: dict[str, list[str]] = {}
    for meal in meals:
        opts = [
            dish_id
            for dish_id, f in facts.items()
            if meal in f.dish.meal_types and _dish_allowed_for_meal(catalog, f, meal)
        ]
        if not opts:
            raise InfeasibleError(
                f"no candidate dish for meal {meal}",
                [Violation(code="NO_CANDIDATE", message=f"meal {meal} has no dishes")],
            )
        options[meal] = opts
        for day in range(1, use_days + 1):
            for dish_id in opts:
                x[(day, meal, dish_id)] = model.NewBoolVar(f"x_{day}_{meal}_{dish_id}")

    # 0. Explicit dish swaps: force the replacement in and the original out
    # at the exact day/meal; the remaining menu is still re-solved under all
    # hard constraints.
    for swap in dish_swaps:
        if (
            swap.day > use_days
            or swap.meal not in options
            or swap.to_dish_id not in options[swap.meal]
            or swap.from_dish_id not in options[swap.meal]
        ):
            raise InfeasibleError(
                "invalid dish swap for solver options",
                [
                    Violation(
                        code="INVALID_DISH_SWAP",
                        message=(
                            f"day {swap.day} {swap.meal}: "
                            f"{swap.from_dish_id} -> {swap.to_dish_id}"
                        ),
                    )
                ],
            )
        model.Add(x[(swap.day, swap.meal, swap.to_dish_id)] == 1)
        model.Add(x[(swap.day, swap.meal, swap.from_dish_id)] == 0)

    # 1. Meal rules
    for day in range(1, use_days + 1):
        for meal in meals:
            rule = canteen.rule(meal)
            model.Add(
                sum(x[(day, meal, d)] for d in options[meal]) >= rule.min_dishes
            )
            model.Add(
                sum(x[(day, meal, d)] for d in options[meal]) <= rule.max_dishes
            )
            for slot, count in rule.required_slots.items():
                terms = [
                    x[(day, meal, d)]
                    for d in options[meal]
                    if facts[d].slot == slot
                ]
                if terms:
                    # required_slots is a minimum: lunch needs at least one
                    # main/side/staple, then reaches min_dishes with extras.
                    model.Add(sum(terms) >= count)

    # 2. Nutrition windows (per diner per meal)
    if "nutrition" not in relax:
        for meal in meals:
            for std in catalog.standards_for(meal):
                for day in range(1, use_days + 1):
                    terms = []
                    for dish_id in options[meal]:
                        value = getattr(facts[dish_id].nutrition_per_serving, std.nutrient)
                        terms.append(x[(day, meal, dish_id)] * round(value * _NUTRIENT_PRECISION))
                    expr = sum(terms)
                    if std.min_value is not None:
                        model.Add(
                            expr
                            >= math.ceil((std.min_value + _EPS) * _NUTRIENT_PRECISION)
                        )
                    if std.max_value is not None:
                        model.Add(
                            expr
                            <= math.floor((std.max_value - _EPS) * _NUTRIENT_PRECISION)
                        )

    # 3. Cost: per meal (per diner) and 28-day total
    diner_count = canteen.diner_count
    if "cost" not in relax:
        for day in range(1, use_days + 1):
            for meal in meals:
                per_diner_budget = int(canteen.budget_per_meal_cny[meal] * 100_000)
                cost_terms = [
                    x[(day, meal, d)] * facts[d].cost_millicents
                    for d in options[meal]
                ]
                model.Add(sum(cost_terms) <= per_diner_budget)
        total_terms = [
            x[key] * facts[key[2]].cost_millicents * diner_count
            for key in x
        ]
        model.Add(sum(total_terms) <= canteen.total_budget_cents * 1000)

    # 4. Repetition: each dish <= max_dish_per_week per 7-day week
    if "repetition" not in relax:
        weeks = (use_days + 6) // 7
        for week in range(weeks):
            first = week * 7 + 1
            last = min(use_days, first + 6)
            for dish_id in facts:
                terms = [
                    x[(day, meal, dish_id)]
                    for day in range(first, last + 1)
                    for meal in meals
                    if (day, meal, dish_id) in x
                ]
                if terms:
                    model.Add(sum(terms) <= canteen.max_dish_per_week)

    # 5. Cuisine streak: no meal is pure-cuisine for > max_streak consecutive days
    if "cuisine" not in relax:
        streak_limit = canteen.max_cuisine_streak_days
        for meal in meals:
            for cuisine in ("chinese", "western"):
                other = "western" if cuisine == "chinese" else "chinese"
                other_dishes = [d for d in options[meal] if facts[d].cuisine == other]
                if not other_dishes:
                    continue
                z: dict[int, cp_model.IntVar] = {}
                for day in range(1, use_days + 1):
                    zb = model.NewBoolVar(f"z_{day}_{meal}_{cuisine}")
                    z[day] = zb
                    # zb == 1 iff no "other" cuisine dish is selected in this meal
                    model.Add(zb + sum(x[(day, meal, d)] for d in other_dishes) >= 1)
                    for d in other_dishes:
                        model.Add(zb + x[(day, meal, d)] <= 1)
                for start in range(1, use_days - streak_limit + 1):
                    window = range(start, start + streak_limit + 1)
                    model.Add(sum(z[d] for d in window) <= streak_limit)

    # 6. Capacity: servings and labor minutes per meal
    for day in range(1, use_days + 1):
        for meal in meals:
            cap = catalog.capacity(meal)
            if "capacity" not in relax:
                model.Add(
                    sum(x[(day, meal, d)] for d in options[meal]) * diner_count
                    <= cap.max_servings
                )
            if "labor" not in relax:
                labor_terms = [
                    x[(day, meal, d)]
                    * facts[d].batches_required
                    * facts[d].time_minutes
                    for d in options[meal]
                ]
                model.Add(sum(labor_terms) <= cap.labor_minutes)

    # Objective: minimize total 28-day cost; every constraint above is hard.
    if objective:
        model.Minimize(
            sum(x[key] * facts[key[2]].cost_millicents * diner_count for key in x)
        )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = seed
    if stop_after_first_solution:
        solver.parameters.stop_after_first_solution = True
    started = time.perf_counter()
    status = solver.Solve(model)
    wall_ms = int((time.perf_counter() - started) * 1000)
    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise InfeasibleError(
            f"canteen solver {status_name}",
            [
                Violation(
                    code="HARD_CONSTRAINTS_INFEASIBLE"
                    if status == cp_model.INFEASIBLE
                    else "SOLVER_UNKNOWN",
                    message=f"solver returned {status_name}",
                )
            ],
        )

    entries: list[CycleMenuEntry] = []
    for day in range(1, use_days + 1):
        for meal in meals:
            for dish_id in options[meal]:
                if solver.Value(x[(day, meal, dish_id)]) == 1:
                    entries.append(
                        CycleMenuEntry(
                            day=day,
                            meal=meal,
                            slot=facts[dish_id].slot,
                            dish_id=dish_id,
                            servings=diner_count,
                        )
                    )
    if start_date is None:
        from datetime import UTC, datetime

        start_date = datetime.now(UTC).date()
    objective_millicents = sum(
        facts[e.dish_id].cost_millicents * e.servings for e in entries
    )
    draft = CycleMenuDraft(
        id=f"cmenu-{uuid.uuid4().hex[:8]}",
        canteen_id=canteen.id,
        start_date=start_date,
        days=use_days,
        entries=tuple(entries),
        status="optimal" if status == cp_model.OPTIMAL else "feasible",
        solve_ms=wall_ms,
        objective_millicents=objective_millicents,
    )
    return SolveResult(
        draft=draft,
        wall_ms=wall_ms,
        constraint_groups=tuple(
            g for g in RELAXABLE_GROUPS if g not in relax
        ),
    )


def diagnose_infeasible(
    catalog: CanteenCatalog,
    *,
    days: int | None = None,
    time_limit_s: float = 20.0,
    workers: int = 8,
    seed: int = 20261216,
    solver_violation_code: str | None = None,
    dish_swaps: tuple[DishSwap, ...] = (),
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Single-constraint relaxation probe.

    Returns ``(solver_status, conflict_groups, probes)``. ``solver_status`` is
    ``infeasible`` only when the original solve *proved* infeasibility and at
    least one single-constraint relaxation is feasible; a timeout is always
    ``unknown`` even if a relaxation happens to succeed. We never disguise an
    unknown as a proven answer.
    """
    probes: list[dict[str, Any]] = []
    conflict_groups: list[str] = []
    for group in RELAXABLE_GROUPS:
        probe_started = time.perf_counter()
        try:
            result = solve_cycle_menu(
                catalog,
                days=days,
                time_limit_s=time_limit_s,
                workers=workers,
                seed=seed,
                relax=frozenset({group}),
                stop_after_first_solution=True,
                dish_swaps=dish_swaps,
            )
            probes.append(
                {
                    "relax": group,
                    "result": "feasible",
                    "status": result.draft.status,
                    "wall_ms": int((time.perf_counter() - probe_started) * 1000),
                }
            )
            conflict_groups.append(group)
        except InfeasibleError as exc:
            probes.append(
                {
                    "relax": group,
                    "result": "infeasible",
                    "violations": [v.code for v in exc.violations],
                    "wall_ms": int((time.perf_counter() - probe_started) * 1000),
                }
            )
    proven = solver_violation_code == "HARD_CONSTRAINTS_INFEASIBLE"
    if proven and conflict_groups:
        return "infeasible", conflict_groups, probes
    return "unknown", conflict_groups, probes


def used_food_grams(draft: CycleMenuDraft, catalog: CanteenCatalog) -> dict[str, float]:
    """Total ingredient grams over the whole cycle menu."""
    used: dict[str, float] = defaultdict(float)
    for entry in draft.entries:
        dish = catalog.dishes[entry.dish_id]
        recipe = catalog.recipes[dish.recipe_id]
        factor = entry.servings / recipe.servings
        for ingredient in recipe.ingredients:
            used[ingredient.food_id] += ingredient.grams * factor
    return dict(used)


def nutrient_totals(draft: CycleMenuDraft, catalog: CanteenCatalog) -> dict[str, int]:
    """Number of menu entries per nutrient name check (sanity helper)."""
    facts = catalog.facts()
    totals: dict[str, int] = {n: 0 for n in NUTRIENTS}
    for entry in draft.entries:
        f = facts[entry.dish_id]
        for n in NUTRIENTS:
            value = getattr(f.nutrition_per_serving, n)
            totals[n] += 1 if value > 0 else 0
    return totals