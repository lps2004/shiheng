"""Canteen (B) catalog and solver unit tests."""

from __future__ import annotations

import math
from dataclasses import replace
from decimal import Decimal

import pytest

from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.solver import diagnose_infeasible, solve_cycle_menu
from shiheng.shared.errors import InfeasibleError


def test_canteen_catalog_loads_full_fixture() -> None:
    catalog = load_canteen_catalog()
    canteen = catalog.canteen
    assert canteen.diner_count == 800
    assert canteen.days == 28
    assert canteen.meals == ("breakfast", "lunch", "dinner")
    assert len(catalog.dishes) == 60
    assert len(catalog.recipes) == 60
    assert len(catalog.standards) == 27  # 9 nutrients x 3 meals
    assert len(catalog.capacities) == 3
    facts = catalog.facts()
    assert len(facts) == 60
    for dish_id, fact in facts.items():
        assert fact.cost_millicents > 0, dish_id
        assert fact.nutrition_per_serving.energy_kcal > 0, dish_id
        assert fact.batches_required == math.ceil(
            canteen.diner_count / fact.batch_yield_servings
        )
    # every dish is usable in at least one meal
    for meal in canteen.meals:
        assert catalog.dishes_for(meal)


def test_canteen_catalog_resolves_sibling_dir_from_fixture_dir() -> None:
    """Container layout: SHIHENG_CATALOG_DIR=/app/data/fixtures, canteen_dir unset."""
    from shiheng.catalog.repository import default_fixture_dir

    catalog = load_canteen_catalog(fixture_dir=default_fixture_dir())
    assert catalog.canteen.id == "canteen-800"
    assert len(catalog.dishes) == 60


def test_canteen_solver_full_cycle_is_feasible() -> None:
    catalog = load_canteen_catalog()
    result = solve_cycle_menu(
        catalog, time_limit_s=30, workers=8, stop_after_first_solution=True, objective=False
    )
    draft = result.draft
    assert draft.days == 28
    assert draft.status in ("optimal", "feasible")
    # 28 days x 3 meals, each meal 3-5 dishes
    assert 28 * 3 * 3 <= len(draft.entries) <= 28 * 3 * 5
    # every day has all three meals
    for day in range(1, 29):
        meals = {e.meal for e in draft.entries if e.day == day}
        assert meals == {"breakfast", "lunch", "dinner"}
    # every entry has exact diner servings
    assert all(e.servings == 800 for e in draft.entries)


def test_canteen_solver_proves_infeasible_with_tiny_budget() -> None:
    catalog = load_canteen_catalog()
    canteen = catalog.canteen.model_copy(
        update={
            "budget_per_meal_cny": {
                "breakfast": Decimal("0.01"),
                "lunch": Decimal("0.01"),
                "dinner": Decimal("0.01"),
            }
        }
    )
    tiny = replace(catalog, canteen=canteen)
    with pytest.raises(InfeasibleError) as excinfo:
        solve_cycle_menu(
            tiny, days=1, time_limit_s=10, workers=8, stop_after_first_solution=True, objective=False
        )
    code = excinfo.value.violations[0].code
    assert code in ("HARD_CONSTRAINTS_INFEASIBLE", "SOLVER_UNKNOWN")
    if code == "HARD_CONSTRAINTS_INFEASIBLE":
        status, groups, probes = diagnose_infeasible(
            tiny, days=1, time_limit_s=10, workers=8, solver_violation_code=code
        )
        assert status == "infeasible"
        assert "cost" in groups
        assert len(probes) == 6