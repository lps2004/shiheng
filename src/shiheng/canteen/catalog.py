"""Canteen (B) catalog loading and derived per-dish facts.

The canteen slice reads its own ``data/canteen`` directory and reuses the
read-only food/price fixtures from ``data/fixtures``. Every derived value
(nutrition per serving, cost per serving, batches required) is computed here
once, then recomputed independently by the verifier.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from shiheng.canteen.models import (
    Canteen,
    CanteenCapacity,
    CanteenStandard,
    Dish,
    DishFacts,
    ProcurementSupplier,
)
from shiheng.catalog.models import FoodItem, Nutrients, PriceEntry, Recipe
from shiheng.shared.errors import NotFoundError, ValidationError

_SCALE = 10_000  # millicents precision for solver arithmetic (0.001 cent)


@dataclass(frozen=True)
class CanteenCatalog:
    canteen: Canteen
    dishes: dict[str, Dish]
    recipes: dict[str, Recipe]
    standards: tuple[CanteenStandard, ...]
    capacities: dict[str, CanteenCapacity]
    procurement: dict[str, ProcurementSupplier]
    foods: dict[str, FoodItem]
    prices: dict[str, PriceEntry]

    def facts(self) -> dict[str, DishFacts]:
        """Per-dish facts for every dish allowed in the canteen."""
        out: dict[str, DishFacts] = {}
        for dish_id, dish in self.dishes.items():
            recipe = self.recipes[dish.recipe_id]
            food_list = [self.foods[i.food_id] for i in recipe.ingredients]
            nutrients = Nutrients(
                energy_kcal=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).energy_kcal
                    for i in recipe.ingredients
                )
                / recipe.servings,
                protein_g=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).protein_g
                    for i in recipe.ingredients
                )
                / recipe.servings,
                fat_g=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).fat_g
                    for i in recipe.ingredients
                )
                / recipe.servings,
                carbs_g=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).carbs_g
                    for i in recipe.ingredients
                )
                / recipe.servings,
                fiber_g=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).fiber_g
                    for i in recipe.ingredients
                )
                / recipe.servings,
                sodium_mg=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).sodium_mg
                    for i in recipe.ingredients
                )
                / recipe.servings,
                calcium_mg=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).calcium_mg
                    for i in recipe.ingredients
                )
                / recipe.servings,
                iron_mg=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).iron_mg
                    for i in recipe.ingredients
                )
                / recipe.servings,
                vitamin_c_mg=sum(
                    self.foods[i.food_id].nutrients_for_grams(i.grams).vitamin_c_mg
                    for i in recipe.ingredients
                )
                / recipe.servings,
            )
            cost_cny = Decimal("0")
            for ingredient in recipe.ingredients:
                price = self.prices[ingredient.food_id]
                cost_cny += price.price_per_kg_cny * Decimal(
                    str(ingredient.grams / 1000.0)
                )
            cost_cny = cost_cny / Decimal(recipe.servings)
            cost_millicents = int((cost_cny * Decimal(100_000)).to_integral_value())
            batches = math.ceil(self.canteen.diner_count / dish.batch_yield_servings)
            allergens = sorted(
                {a for f in food_list for a in f.allergens}
            )
            out[dish_id] = DishFacts(
                dish=dish,
                recipe_id=dish.recipe_id,
                name=dish.name,
                slot=recipe.slot,
                cuisine=recipe.cuisine,
                equipment=tuple(sorted(recipe.equipment)),
                time_minutes=recipe.time_minutes,
                batch_yield_servings=dish.batch_yield_servings,
                batches_required=batches,
                nutrition_per_serving=nutrients,
                cost_millicents=cost_millicents,
                allergens=tuple(allergens),
            )
        return out

    def dishes_for(self, meal: str) -> list[Dish]:
        return [d for d in self.dishes.values() if meal in d.meal_types]

    def standards_for(self, meal: str) -> list[CanteenStandard]:
        return [s for s in self.standards if s.meal_type == meal]

    def standard(self, meal: str, nutrient: str) -> CanteenStandard | None:
        for s in self.standards:
            if s.meal_type == meal and s.nutrient == nutrient:
                return s
        return None

    def capacity(self, meal: str) -> CanteenCapacity:
        try:
            return self.capacities[meal]
        except KeyError as exc:
            raise NotFoundError(f"missing capacity for meal {meal}") from exc


def load_canteen_catalog(canteen_dir: Path | None = None, fixture_dir: Path | None = None) -> CanteenCatalog:
    """Load and cross-validate the canteen fixtures.

    Resolution: an explicit ``canteen_dir`` wins; otherwise, when a
    ``fixture_dir`` is given (e.g. ``/app/data/fixtures`` in the container),
    the canteen fixtures are expected at its sibling ``../canteen``; only when
    neither is given do we fall back to the repository layout.
    """
    root = Path(__file__).resolve().parents[3]
    fixture_path = Path(fixture_dir) if fixture_dir is not None else root / "data" / "fixtures"
    if canteen_dir is not None:
        canteen_path = Path(canteen_dir)
    elif fixture_dir is not None:
        canteen_path = fixture_path.parent / "canteen"
    else:
        canteen_path = root / "data" / "canteen"
    canteen_dir = canteen_path
    fixture_dir = fixture_path
    canteen = _load_one(canteen_dir / "canteen.json", Canteen)
    dishes = _load_list(canteen_dir / "dishes.json", Dish)
    recipes = _load_list(canteen_dir / "recipes.json", Recipe)
    standards = _load_list(canteen_dir / "standards.json", CanteenStandard)
    capacities = _load_list(canteen_dir / "capacity.json", CanteenCapacity)
    procurement = _load_list(canteen_dir / "procurement.json", ProcurementSupplier)
    foods = _load_list(fixture_dir / "foods.json", FoodItem)
    prices = _load_list(fixture_dir / "prices.json", PriceEntry)

    food_map = {f.id: f for f in foods}
    price_map = {p.food_id: p for p in prices}
    recipe_map = {r.id: r for r in recipes}
    dish_map = {d.id: d for d in dishes}
    if len(dish_map) != len(dishes):
        raise ValidationError("duplicate dish id")
    if len(recipe_map) != len(recipes):
        raise ValidationError("duplicate canteen recipe id")
    if len(food_map) != len(foods):
        raise ValidationError("duplicate food id")

    for dish in dishes:
        if dish.recipe_id not in recipe_map:
            raise ValidationError(f"dish {dish.id} references unknown recipe {dish.recipe_id}")
        if not dish.meal_types:
            raise ValidationError(f"dish {dish.id} has no meal_types")
    for recipe in recipes:
        for ingredient in recipe.ingredients:
            if ingredient.food_id not in food_map:
                raise ValidationError(
                    f"canteen recipe {recipe.id} references unknown food {ingredient.food_id}"
                )
            if ingredient.food_id not in price_map:
                raise ValidationError(
                    f"canteen recipe {recipe.id} food {ingredient.food_id} has no price"
                )
    for meal in canteen.meals:
        allowed_dishes = [d for d in dishes if meal in d.meal_types]
        if not allowed_dishes:
            raise ValidationError(f"no dishes for meal {meal}")
        rule = canteen.rule(meal)
        for slot, count in rule.required_slots.items():
            have = sum(1 for d in allowed_dishes if recipe_map[d.recipe_id].slot == slot)
            if have < count:
                raise ValidationError(
                    f"meal {meal} requires {count} {slot} dishes but only {have} exist"
                )
        if meal not in {c.meal_type for c in capacities}:
            raise ValidationError(f"missing capacity for meal {meal}")
        meal_std = [s for s in standards if s.meal_type == meal]
        if not meal_std:
            raise ValidationError(f"no standards for meal {meal}")
    for std in standards:
        if std.min_value is not None and std.max_value is not None and std.min_value > std.max_value:
            raise ValidationError(f"standard {std.meal_type}:{std.nutrient} min > max")

    return CanteenCatalog(
        canteen=canteen,
        dishes=dish_map,
        recipes=recipe_map,
        standards=tuple(standards),
        capacities={c.meal_type: c for c in capacities},
        procurement={p.food_id: p for p in procurement},
        foods=food_map,
        prices=price_map,
    )


def _load_one(path: Path, model: type[Any]) -> Any:
    if not path.exists():
        raise NotFoundError(f"fixture not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON {path.name}: {exc}") from exc
    return TypeAdapter(model).validate_python(payload)


def _load_list(path: Path, model: type[Any]) -> list[Any]:
    if not path.exists():
        raise NotFoundError(f"fixture not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON {path.name}: {exc}") from exc
    return list(TypeAdapter(list[model]).validate_python(payload))  # type: ignore[valid-type]


def iter_foods_with_usage(catalog: CanteenCatalog, facts: dict[str, DishFacts]) -> Iterable[str]:
    used: set[str] = set()
    for dish in catalog.dishes.values():
        for ingredient in catalog.recipes[dish.recipe_id].ingredients:
            used.add(ingredient.food_id)
    return sorted(used)