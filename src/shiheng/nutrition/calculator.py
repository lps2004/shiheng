"""Nutrition calculation and per-member targets."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from shiheng.catalog.models import FoodItem, Household, Member, Nutrients, Recipe
from shiheng.shared.units import clamp


class NutritionSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recipe_id: str
    servings: int
    total: Nutrients
    per_serving: Nutrients
    per_100g_cooked: Nutrients
    cooking_yield: float
    source: str = "fixture-nutrients-v0.1"


def cooked_grams(recipe: Recipe, foods: dict[str, FoodItem]) -> float:
    edible = sum(
        ingredient.grams * foods[ingredient.food_id].edible_portion
        for ingredient in recipe.ingredients
    )
    return edible * recipe.cooking_yield


def recipe_snapshot(recipe: Recipe, foods: dict[str, FoodItem]) -> NutritionSnapshot:
    total = Nutrients(energy_kcal=0, protein_g=0, fat_g=0, carbs_g=0)
    for ingredient in recipe.ingredients:
        food = foods[ingredient.food_id]
        total = total + food.nutrients_for_grams(ingredient.grams)
    per_serving = total.scaled(1.0 / recipe.servings)
    grams = cooked_grams(recipe, foods)
    per_100g = total.scaled(100.0 / grams) if grams > 0 else total.scaled(0)
    return NutritionSnapshot(
        recipe_id=recipe.id,
        servings=recipe.servings,
        total=total,
        per_serving=per_serving,
        per_100g_cooked=per_100g,
        cooking_yield=recipe.cooking_yield,
    )


class NutritionTarget(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    member_id: str
    energy_kcal: float
    energy_min_kcal: float
    energy_max_kcal: float
    protein_min_g: float
    fat_min_g: float
    fat_max_g: float
    carbs_min_g: float
    carbs_max_g: float
    sodium_max_mg: float = 2300
    calcium_min_mg: float = 800
    iron_min_mg: float
    vitamin_c_min_mg: float = 100
    source: str = "Mifflin-St Jeor + DRIs 2023 fixture approximation"
    version: str = "0.1"


class MemberTarget(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    member: Member
    target: NutritionTarget
    portion_factor: float = Field(gt=0, le=2.0)


def _bmr(member: Member) -> float:
    base = 10.0 * member.weight_kg + 6.25 * member.height_cm - 5.0 * member.age
    return base + (5.0 if member.sex == "male" else -161.0)


def _energy_target(member: Member) -> float:
    if member.age < 18:
        # Simple age-based fixture target; not a clinical formula.
        return 1100.0 + 45.0 * member.age
    activity = {
        "sedentary": 1.2,
        "light": 1.375,
        "moderate": 1.55,
        "active": 1.725,
    }[member.activity_level]
    goal = {"maintain": 1.0, "lose": 0.85, "gain": 1.1}[member.goal]
    return _bmr(member) * activity * goal


def target_for_member(member: Member) -> MemberTarget:
    energy = _energy_target(member)
    protein = max(1.2 * member.weight_kg, 0.9 * energy * 0.15 / 4.0)
    fat_min = 0.20 * energy / 9.0
    fat_max = 0.35 * energy / 9.0
    carbs_min = 0.45 * energy / 4.0
    carbs_max = 0.65 * energy / 4.0
    iron_min = 18.0 if member.sex == "female" and member.age >= 18 else 10.0
    target = NutritionTarget(
        member_id=member.id,
        energy_kcal=energy,
        energy_min_kcal=0.90 * energy,
        energy_max_kcal=1.10 * energy,
        protein_min_g=0.90 * protein,
        fat_min_g=fat_min,
        fat_max_g=fat_max,
        carbs_min_g=carbs_min,
        carbs_max_g=carbs_max,
        iron_min_mg=iron_min,
    )
    return MemberTarget(
        member=member,
        target=target,
        portion_factor=clamp(energy / 2000.0, 0.6, 1.5),
    )


def targets_for_household(household: Household) -> dict[str, MemberTarget]:
    return {member.id: target_for_member(member) for member in household.members}


def household_portion_units(household: Household) -> float:
    return sum(target_for_member(member).portion_factor for member in household.members)