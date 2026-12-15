from __future__ import annotations

from decimal import Decimal

import pytest

from shiheng.catalog.models import Household, InventoryLot
from shiheng.catalog.repository import Catalog
from shiheng.planning.replanning import replan_week
from shiheng.planning.solver import plan_week
from shiheng.verifier.verifier import verify_plan


def _low_stock_catalog(base: Catalog, household_id: str = "h1", factor: float = 0.05) -> Catalog:
    def scale(household: Household) -> Household:
        if household.id != household_id:
            return household
        lots = [
            InventoryLot(
                food_id=lot.food_id,
                grams=max(300.0, round(lot.grams * factor, 1)),
                expires_in_days=lot.expires_in_days,
                note=lot.note,
            )
            for lot in household.inventory
        ]
        return household.model_copy(update={"inventory": lots})

    return Catalog(
        foods=list(base.foods.values()),
        recipes=list(base.recipes.values()),
        prices=list(base.prices.values()),
        households=[scale(household) for household in base.households.values()],
    )


@pytest.fixture(scope="module")
def base_week(catalog: Catalog):
    low_stock = _low_stock_catalog(catalog, "h1", 0.05)
    return low_stock, plan_week(low_stock, "h1", time_limit_s=4.0, workers=1)


def test_replan_budget_and_freeze_day(base_week) -> None:
    low_stock, base = base_week
    replanned = replan_week(
        low_stock,
        base,
        budget_cny=Decimal("260"),
        freeze_days=(1,),
        time_limit_s=4.0,
        workers=1,
    )
    report = verify_plan(low_stock, replanned)

    assert report.passed, [violation.as_dict() for violation in report.violations]
    assert replanned.version == 2
    assert replanned.parent_plan_id == base.id
    assert replanned.total_cost_cents <= 26000 * 103 // 100
    assert [item.recipe_id for item in replanned.days[0].items] == [
        item.recipe_id for item in base.days[0].items
    ]


def test_replan_add_allergy_excludes_recipe(base_week) -> None:
    low_stock, base = base_week
    replanned = replan_week(
        low_stock,
        base,
        add_allergies={"h1-m1": frozenset({"milk"})},
        time_limit_s=4.0,
        workers=1,
    )
    report = verify_plan(low_stock, replanned)

    assert report.passed, [violation.as_dict() for violation in report.violations]
    for day in replanned.days:
        for item in day.items:
            assert "milk" not in low_stock.recipe_allergens(item.recipe_id)


def test_replan_inventory_change(base_week) -> None:
    low_stock, base = base_week
    household = low_stock.household("h1")
    new_inventory = [
        InventoryLot(
            food_id=lot.food_id,
            grams=500.0,
            expires_in_days=lot.expires_in_days,
            note="replan fixture",
        )
        for lot in household.inventory
    ]
    replanned = replan_week(
        low_stock,
        base,
        inventory=new_inventory,
        time_limit_s=4.0,
        workers=1,
    )
    report = verify_plan(low_stock, replanned)

    assert report.passed, [violation.as_dict() for violation in report.violations]
    assert replanned.version == 2
    assert all(item.stock_g <= 500.0 for item in replanned.grocery.items)


def test_fefo_inventory_allocation(catalog: Catalog) -> None:
    household = catalog.household("h1")
    uses = household.allocate_inventory("rice", 1500, min_shelf_life_days=1)
    assert uses
    assert [use.expires_in_days for use in uses] == sorted(
        use.expires_in_days for use in uses
    )
    assert sum(use.grams for use in uses) == pytest.approx(1500, abs=1e-6)