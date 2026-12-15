"""Deterministic candidate filtering before CP-SAT."""

from __future__ import annotations

from collections import defaultdict

from shiheng.catalog.models import Household, Member, Recipe
from shiheng.catalog.repository import Catalog
from shiheng.nutrition.calculator import household_portion_units
from shiheng.planning.models import MEALS, SLOTS, CandidateSet, ExcludedRecipe

DIET_RANK = {"omnivore": 0, "pescatarian": 1, "vegetarian": 2, "vegan": 3}


def strictest_diet(members: list[Member]) -> str:
    return max((member.diet_pattern for member in members), key=lambda d: DIET_RANK[d])


def diet_allows(recipe: Recipe, diet: str) -> bool:
    tags = recipe.diet_tags
    if diet == "omnivore":
        return True
    if diet == "pescatarian":
        return bool(tags & {"pescatarian", "vegetarian", "vegan"})
    if diet == "vegetarian":
        return bool(tags & {"vegetarian", "vegan"})
    if diet == "vegan":
        return "vegan" in tags
    return False


def _required_grams(recipe: Recipe, portion_units: float) -> dict[str, float]:
    factor = portion_units / recipe.servings
    required: dict[str, float] = defaultdict(float)
    for ingredient in recipe.ingredients:
        required[ingredient.food_id] += ingredient.grams * factor
    return dict(required)


def excluded_reasons(
    recipe: Recipe,
    household: Household,
    catalog: Catalog,
    portion_units: float,
    *,
    require_inventory: bool = True,
) -> tuple[str, ...]:
    reasons: list[str] = []
    allergies = set().union(*(member.allergies for member in household.members))
    recipe_allergens = recipe.allergens(catalog.foods)
    if allergies & recipe_allergens:
        reasons.append(f"allergen:{','.join(sorted(allergies & recipe_allergens))}")

    diet = strictest_diet(household.members)
    if not diet_allows(recipe, diet):
        reasons.append(f"diet:{diet}")

    if not recipe.equipment.issubset(household.equipment):
        missing = sorted(recipe.equipment - household.equipment)
        reasons.append(f"equipment:{','.join(missing)}")

    if recipe.time_minutes > household.max_cook_minutes:
        reasons.append(f"time:{recipe.time_minutes}>{household.max_cook_minutes}")

    available = household.available_grams(catalog.foods)
    if require_inventory:
        for food_id, required in _required_grams(recipe, portion_units).items():
            if required > available.get(food_id, 0.0) + 1e-9:
                reasons.append(f"inventory:{food_id}")

    return tuple(reasons)


def build_candidate_set(
    catalog: Catalog,
    household: Household,
    *,
    require_inventory: bool = True,
    exclude_recipe_ids: frozenset[str] = frozenset(),
) -> CandidateSet:
    portion_units = household_portion_units(household)
    by_meal_slot: dict[str, tuple[str, ...]] = {}
    excluded: list[ExcludedRecipe] = []
    seen_excluded: set[str] = set()

    for meal in MEALS:
        for slot in SLOTS:
            candidates: list[str] = []
            for recipe in catalog.recipes.values():
                if recipe.slot != slot:
                    continue
                if recipe.id in exclude_recipe_ids:
                    if recipe.id not in seen_excluded:
                        excluded.append(
                            ExcludedRecipe(recipe_id=recipe.id, reasons=("user_excluded",))
                        )
                        seen_excluded.add(recipe.id)
                    continue
                reasons = excluded_reasons(
                    recipe,
                    household,
                    catalog,
                    portion_units,
                    require_inventory=require_inventory,
                )
                if reasons:
                    excluded.append(ExcludedRecipe(recipe_id=recipe.id, reasons=reasons))
                else:
                    candidates.append(recipe.id)
            by_meal_slot[f"{meal}:{slot}"] = tuple(sorted(candidates))

    # Deduplicate exclusions: a recipe is checked once per slot, so keep one entry
    # per recipe with the union of reasons.
    merged: dict[str, set[str]] = defaultdict(set)
    for item in excluded:
        merged[item.recipe_id].update(item.reasons)
    excluded_unique = tuple(
        ExcludedRecipe(recipe_id=recipe_id, reasons=tuple(sorted(reasons)))
        for recipe_id, reasons in sorted(merged.items())
    )

    return CandidateSet(
        household_id=household.id,
        portion_units=portion_units,
        by_meal_slot=by_meal_slot,
        excluded=excluded_unique,
    )