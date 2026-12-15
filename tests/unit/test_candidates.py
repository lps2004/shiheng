from shiheng.catalog.repository import Catalog
from shiheng.planning.candidates import build_candidate_set, diet_allows
from shiheng.planning.models import MEALS, SLOTS


def _candidates(catalog: Catalog, household_id: str, meal: str, slot: str) -> tuple[str, ...]:
    return build_candidate_set(catalog, catalog.household(household_id)).candidates(meal, slot)  # type: ignore[arg-type]


def test_catalog_counts(catalog: Catalog) -> None:
    assert len(catalog.foods) >= 20
    assert len(catalog.recipes) >= 5
    assert len(catalog.households) == 3


def test_h3_excludes_milk_and_oven_recipes(catalog: Catalog) -> None:
    candidates = build_candidate_set(catalog, catalog.household("h3"))
    all_ids = {rid for values in candidates.by_meal_slot.values() for rid in values}
    assert "oat_milk_bowl" not in all_ids
    assert "salmon_sweet_potato" not in all_ids


def test_h1_allows_oven_recipe(catalog: Catalog) -> None:
    candidates = build_candidate_set(catalog, catalog.household("h1"))
    ids = candidates.candidates("lunch", "main")
    assert "salmon_sweet_potato" in ids


def test_every_slot_has_candidates_for_all_households(catalog: Catalog) -> None:
    for household_id in catalog.households:
        candidates = build_candidate_set(catalog, catalog.household(household_id))
        assert not candidates.empty_slots(), household_id
        for meal in MEALS:
            for slot in SLOTS:
                assert candidates.candidates(meal, slot), (household_id, meal, slot)


def test_diet_rules() -> None:
    from shiheng.catalog.models import Recipe, RecipeIngredient

    vegan = Recipe(
        id="v",
        name="v",
        cuisine="chinese",
        slot="side",
        ingredients=[RecipeIngredient(food_id="x", grams=10)],
        steps=["a", "b"],
        diet_tags=["vegan", "vegetarian"],
    )
    meat = Recipe(
        id="m",
        name="m",
        cuisine="chinese",
        slot="main",
        ingredients=[RecipeIngredient(food_id="x", grams=10)],
        steps=["a", "b"],
        diet_tags=["omnivore"],
    )
    assert diet_allows(vegan, "vegan")
    assert diet_allows(vegan, "vegetarian")
    assert diet_allows(vegan, "pescatarian")
    assert not diet_allows(meat, "vegetarian")
    assert not diet_allows(meat, "vegan")