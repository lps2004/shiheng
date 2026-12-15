"""Twenty deliberately broken plans used to prove the verifier catches errors."""

from __future__ import annotations

from dataclasses import dataclass

from shiheng.catalog.repository import Catalog
from shiheng.planning.models import MEALS, Plan, PlanItem


@dataclass(frozen=True)
class SeedErrorCase:
    name: str
    expected_code: str
    plan: Plan


def _first_item(plan: Plan) -> PlanItem:
    return plan.days[0].items[0]


def _with_items(plan: Plan, items: list[PlanItem], **updates: object) -> Plan:
    day = plan.days[0].model_copy(update={"items": items})
    return plan.model_copy(update={"days": [day], **updates})


def _single_recipe_items(
    catalog: Catalog,
    plan: Plan,
    recipe_id: str,
    *,
    count: int = 9,
) -> list[PlanItem]:
    recipe = catalog.recipe(recipe_id)
    servings = plan.days[0].items[0].servings
    cost = catalog.recipe_cost_cents(recipe_id, servings)
    items: list[PlanItem] = []
    for index in range(count):
        items.append(
            PlanItem(
                meal=MEALS[index % len(MEALS)],
                slot=recipe.slot,
                recipe_id=recipe_id,
                servings=servings,
                cost_cents=cost,
            )
        )
    return items


def build_seed_error_cases(plan: Plan, catalog: Catalog) -> list[SeedErrorCase]:
    cases: list[SeedErrorCase] = []
    first = _first_item(plan)

    # 1. Allergen: h3 has a milk allergy; oat_milk_bowl contains milk.
    items = list(plan.days[0].items)
    oat = catalog.recipe("oat_milk_bowl")
    items[0] = first.model_copy(update={"recipe_id": oat.id, "cost_cents": catalog.recipe_cost_cents(oat.id, first.servings)})
    cases.append(SeedErrorCase("allergen", "ALLERGEN", _with_items(plan, items)))

    # 2-10. Nutrient windows via single-recipe plans.
    nutrient_recipes = [
        ("energy_low", "broccoli_carrot", "ENERGY_LOW"),
        ("energy_high", "salmon_sweet_potato", "ENERGY_HIGH"),
        ("protein_low", "broccoli_carrot", "PROTEIN_LOW"),
        ("fat_high", "tofu_mushroom", "FAT_HIGH"),
        ("carbs_low", "chicken_broccoli", "CARBS_LOW"),
        ("sodium_high", "tofu_mushroom", "SODIUM_HIGH"),
        ("calcium_low", "rice_bowl", "CALCIUM_LOW"),
        ("iron_low", "broccoli_carrot", "IRON_LOW"),
        ("vitamin_c_low", "rice_bowl", "VITAMIN_C_LOW"),
    ]
    for name, recipe_id, code in nutrient_recipes:
        items = _single_recipe_items(catalog, plan, recipe_id)
        cases.append(SeedErrorCase(name, code, _with_items(plan, items)))

    # 11. Budget: expensive salmon plan with honest per-item costs.
    expensive = _single_recipe_items(catalog, plan, "salmon_sweet_potato")
    cases.append(
        SeedErrorCase(
            "budget",
            "BUDGET",
            _with_items(plan, expensive, total_cost_cents=sum(i.cost_cents for i in expensive)),
        )
    )

    # 12. Inventory: 30 chicken portions exceed the 20 kg fixture stock.
    excess = _single_recipe_items(catalog, plan, "chicken_broccoli", count=30)
    cases.append(SeedErrorCase("inventory", "INVENTORY", _with_items(plan, excess)))

    # 13-14. Bad portions bypass Pydantic validation on purpose.
    bad = first.model_copy()
    bad_negative = PlanItem.model_construct(
        meal=bad.meal,
        slot=bad.slot,
        recipe_id=bad.recipe_id,
        servings=-1.0,
        cost_cents=bad.cost_cents,
    )
    cases.append(
        SeedErrorCase(
            "portion_negative",
            "BAD_PORTION",
            _with_items(plan, [bad_negative, *plan.days[0].items[1:]]),
        )
    )
    bad_zero = PlanItem.model_construct(
        meal=bad.meal,
        slot=bad.slot,
        recipe_id=bad.recipe_id,
        servings=0.0,
        cost_cents=bad.cost_cents,
    )
    cases.append(
        SeedErrorCase(
            "portion_zero",
            "BAD_PORTION",
            _with_items(plan, [bad_zero, *plan.days[0].items[1:]]),
        )
    )

    # 15. Missing slot.
    cases.append(
        SeedErrorCase(
            "missing_slot",
            "MISSING_SLOT",
            _with_items(plan, plan.days[0].items[1:]),
        )
    )

    # 16. Unknown recipe.
    items = list(plan.days[0].items)
    items[0] = first.model_copy(update={"recipe_id": "ghost_recipe"})
    cases.append(SeedErrorCase("unknown_recipe", "UNKNOWN_RECIPE", _with_items(plan, items)))

    # 17. Slot mismatch: rice is a staple but item claims main.
    items = list(plan.days[0].items)
    items[0] = first.model_copy(
        update={"recipe_id": "rice_bowl", "slot": "main", "cost_cents": catalog.recipe_cost_cents("rice_bowl", first.servings)}
    )
    cases.append(SeedErrorCase("slot_mismatch", "SLOT_MISMATCH", _with_items(plan, items)))

    # 18. Item cost mismatch.
    items = list(plan.days[0].items)
    items[0] = first.model_copy(update={"cost_cents": first.cost_cents + 100})
    cases.append(SeedErrorCase("cost_mismatch", "COST_MISMATCH", _with_items(plan, items)))

    # 19. Total cost mismatch.
    cases.append(
        SeedErrorCase(
            "total_cost_mismatch",
            "TOTAL_COST_MISMATCH",
            plan.model_copy(update={"total_cost_cents": plan.total_cost_cents + 100}),
        )
    )

    # 20. Equipment: h3 has no oven, but salmon requires one.
    items = list(plan.days[0].items)
    salmon = catalog.recipe("salmon_sweet_potato")
    items[0] = first.model_copy(
        update={
            "recipe_id": salmon.id,
            "slot": salmon.slot,
            "cost_cents": catalog.recipe_cost_cents(salmon.id, first.servings),
        }
    )
    cases.append(SeedErrorCase("equipment_missing", "EQUIPMENT_MISSING", _with_items(plan, items)))

    assert len(cases) == 20
    return cases