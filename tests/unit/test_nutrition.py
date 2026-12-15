from shiheng.catalog.models import FoodItem, Nutrients, Recipe, RecipeIngredient
from shiheng.catalog.repository import Catalog
from shiheng.nutrition.calculator import (
    cooked_grams,
    recipe_snapshot,
    target_for_member,
    targets_for_household,
)


def _food(food_id: str, *, energy: float = 100, edible: float = 1.0) -> FoodItem:
    return FoodItem(
        id=food_id,
        name=food_id,
        category="test",
        edible_portion=edible,
        nutrients=Nutrients(
            energy_kcal=energy,
            protein_g=10,
            fat_g=5,
            carbs_g=10,
        ),
        source_id="test",
    )


def test_recipe_snapshot_scales_and_handles_cooking_yield() -> None:
    foods = {"rice": _food("rice", energy=200)}
    recipe = Recipe(
        id="r",
        name="r",
        cuisine="chinese",
        slot="staple",
        ingredients=[RecipeIngredient(food_id="rice", grams=200)],
        steps=["a", "b"],
        servings=2,
        cooking_yield=0.5,
    )
    snapshot = recipe_snapshot(recipe, foods)
    assert snapshot.total.energy_kcal == 400
    assert snapshot.per_serving.energy_kcal == 200
    assert cooked_grams(recipe, foods) == 100
    assert snapshot.per_100g_cooked.energy_kcal == 400


def test_edible_portion_applies_before_nutrients() -> None:
    foods = {"rice": _food("rice", energy=200, edible=0.5)}
    recipe = Recipe(
        id="r",
        name="r",
        cuisine="chinese",
        slot="staple",
        ingredients=[RecipeIngredient(food_id="rice", grams=100)],
        steps=["a", "b"],
        servings=1,
    )
    snapshot = recipe_snapshot(recipe, foods)
    assert snapshot.total.energy_kcal == 100


def test_targets_are_member_specific(catalog: Catalog) -> None:
    household = catalog.household("h2")
    targets = targets_for_household(household)
    assert len(targets) == 4
    assert targets["h2-m1"].target.energy_kcal > targets["h2-c2"].target.energy_kcal
    assert targets["h2-m2"].target.iron_min_mg == 18
    assert targets["h2-m1"].target.iron_min_mg == 10


def test_target_for_member_is_stable(catalog: Catalog) -> None:
    member = catalog.household("h1").members[0]
    a = target_for_member(member)
    b = target_for_member(member)
    assert a == b
    assert 0.6 <= a.portion_factor <= 1.5


def test_snapshot_matches_manual_sum(catalog: Catalog) -> None:
    recipe = catalog.recipe("tomato_egg")
    manual_energy = 0.0
    manual_protein = 0.0
    for ingredient in recipe.ingredients:
        food = catalog.food(ingredient.food_id)
        factor = ingredient.grams * food.edible_portion / 100.0
        manual_energy += food.nutrients.energy_kcal * factor
        manual_protein += food.nutrients.protein_g * factor
    snapshot = recipe_snapshot(recipe, catalog.foods)
    assert abs(snapshot.total.energy_kcal - manual_energy) < 1e-9
    assert abs(snapshot.total.protein_g - manual_protein) < 1e-9
    assert abs(snapshot.total.energy_kcal - snapshot.per_serving.energy_kcal * recipe.servings) < 1e-9