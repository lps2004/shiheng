from __future__ import annotations

from collections import Counter

from shiheng.catalog.models import Household, InventoryLot
from shiheng.catalog.repository import Catalog
from shiheng.planning.revisions import as_next_revision, diff_plans
from shiheng.planning.solver import plan_one_day, plan_week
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


def test_week_plan_passes_with_grocery(catalog: Catalog) -> None:
    low_stock = _low_stock_catalog(catalog, "h1", 0.05)
    plan = plan_week(low_stock, "h1", time_limit_s=4.0, workers=1)
    report = verify_plan(low_stock, plan)

    assert report.passed, [violation.as_dict() for violation in report.violations]
    assert len(plan.days) == 7
    assert sum(len(day.items) for day in plan.days) == 63
    assert plan.grocery is not None
    assert plan.grocery.total_cost_cents == plan.total_cost_cents
    assert plan.grocery.total_cost_cents <= plan.grocery.budget_cents * 103 // 100
    assert any(item.pack_count > 0 for item in plan.grocery.items)


def test_grocery_pack_rounding_is_consistent(catalog: Catalog) -> None:
    low_stock = _low_stock_catalog(catalog, "h1", 0.05)
    plan = plan_week(low_stock, "h1", time_limit_s=4.0, workers=1)
    assert plan.grocery is not None
    for item in plan.grocery.items:
        assert abs(item.purchase_g - item.pack_count * item.pack_size_g) < 1e-6
        assert item.cost_cents == item.pack_count * item.pack_price_cents
        assert item.required_g <= item.stock_g + item.purchase_g + 1e-6
        assert item.waste_g >= 0


def test_week_plan_respects_strict_diversity_caps(catalog: Catalog) -> None:
    low_stock = _low_stock_catalog(catalog, "h1", 0.05)
    plan = plan_week(low_stock, "h1", time_limit_s=4.0, workers=1)

    by_slot: dict[str, list[str]] = {"main": [], "side": [], "staple": []}
    for day in plan.days:
        for item in day.items:
            by_slot[item.slot].append(item.recipe_id)

    assert len(by_slot["main"]) == 21
    for slot, limit in (("main", 4), ("side", 6), ("staple", 7)):
        counts = Counter(by_slot[slot])
        assert counts, slot
        assert max(counts.values()) <= limit


def test_version_diff_and_next_revision(catalog: Catalog) -> None:
    base = plan_one_day(catalog, "h1")
    day = base.days[0]
    first = day.items[0]
    alternative = next(
        recipe
        for recipe in catalog.recipes.values()
        if recipe.slot == first.slot and recipe.id != first.recipe_id
    )
    replacement = first.model_copy(update={"recipe_id": alternative.id, "slot": first.slot})
    changed_day = day.model_copy(update={"items": [replacement, *day.items[1:]]})
    changed = base.model_copy(update={"days": [changed_day], "total_cost_cents": base.total_cost_cents + 1})

    diff = diff_plans(base, changed)
    assert not diff.is_empty
    assert len(diff.changes) == 1
    assert diff.changes[0].old_recipe_id == first.recipe_id
    assert diff.changes[0].new_recipe_id == alternative.id
    assert diff.cost_delta_cents == 1

    next_plan = as_next_revision(base, changed)
    assert base.version == 1
    assert next_plan.version == 2
    assert next_plan.parent_plan_id == base.id


def test_grocery_seed_errors_are_caught(catalog: Catalog) -> None:
    low_stock = _low_stock_catalog(catalog, "h1", 0.05)
    plan = plan_week(low_stock, "h1", time_limit_s=4.0, workers=1)
    assert plan.grocery is not None
    grocery = plan.grocery
    first = grocery.items[0]

    pack_bad = first.model_copy(update={"purchase_g": first.purchase_g + 1})
    pack_plan = plan.model_copy(
        update={
            "grocery": grocery.model_copy(
                update={"items": (pack_bad, *grocery.items[1:])}
            )
        }
    )
    assert "PACK_MISMATCH" in verify_plan(low_stock, pack_plan).codes()

    cost_bad = first.model_copy(update={"cost_cents": first.cost_cents + 1})
    cost_plan = plan.model_copy(
        update={
            "grocery": grocery.model_copy(
                update={"items": (cost_bad, *grocery.items[1:])}
            )
        }
    )
    assert "PACK_COST_MISMATCH" in verify_plan(low_stock, cost_plan).codes()

    total_plan = plan.model_copy(
        update={
            "grocery": grocery.model_copy(
                update={"total_cost_cents": grocery.total_cost_cents + 1}
            )
        }
    )
    assert "GROCERY_TOTAL_MISMATCH" in verify_plan(low_stock, total_plan).codes()