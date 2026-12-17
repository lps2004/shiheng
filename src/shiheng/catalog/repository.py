"""Catalog repository and fixture loading."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from shiheng.catalog.models import (
    FoodItem,
    Household,
    InventoryLot,
    Nutrients,
    PriceEntry,
    Recipe,
)
from shiheng.shared.errors import NotFoundError, ValidationError


class Catalog:
    """In-memory catalog with validated cross-references."""

    def __init__(
        self,
        foods: list[FoodItem],
        recipes: list[Recipe],
        prices: list[PriceEntry],
        households: list[Household],
    ) -> None:
        self.foods: dict[str, FoodItem] = {food.id: food for food in foods}
        self.recipes: dict[str, Recipe] = {recipe.id: recipe for recipe in recipes}
        self.prices: dict[str, PriceEntry] = {price.food_id: price for price in prices}
        self.households: dict[str, Household] = {
            household.id: household for household in households
        }
        self._validate()

    @classmethod
    def from_dir(cls, directory: Path) -> Catalog:
        directory = Path(directory)
        foods = _load_list(directory / "foods.json", FoodItem)
        recipes = _load_list(directory / "recipes.json", Recipe)
        prices = _load_list(directory / "prices.json", PriceEntry)
        households = _load_list(directory / "households.json", Household)
        return cls(foods=foods, recipes=recipes, prices=prices, households=households)

    def _validate(self) -> None:
        if len(self.foods) != len(list(self.foods.values())):
            raise ValidationError("duplicate food id")
        for recipe in self.recipes.values():
            if not recipe.ingredients:
                raise ValidationError(f"recipe {recipe.id} has no ingredients")
            for ingredient in recipe.ingredients:
                if ingredient.food_id not in self.foods:
                    raise ValidationError(
                        f"recipe {recipe.id} references unknown food {ingredient.food_id}"
                    )
        for food_id in self.foods:
            if food_id not in self.prices:
                raise ValidationError(f"food {food_id} has no price entry")
        for household in self.households.values():
            for lot in household.inventory:
                if lot.food_id not in self.foods:
                    raise ValidationError(
                        f"household {household.id} inventory references unknown food {lot.food_id}"
                    )

    def food(self, food_id: str) -> FoodItem:
        try:
            return self.foods[food_id]
        except KeyError as exc:
            raise NotFoundError(f"unknown food: {food_id}") from exc

    def recipe(self, recipe_id: str) -> Recipe:
        try:
            return self.recipes[recipe_id]
        except KeyError as exc:
            raise NotFoundError(f"unknown recipe: {recipe_id}") from exc

    def household(self, household_id: str) -> Household:
        try:
            return self.households[household_id]
        except KeyError as exc:
            raise NotFoundError(f"unknown household: {household_id}") from exc

    def register_household(self, household: Household) -> None:
        """Register a derived household (e.g. from a natural-language draft)."""
        if household.id in self.households:
            raise ValidationError(f"household already exists: {household.id}")
        for lot in household.inventory:
            if lot.food_id not in self.foods:
                raise ValidationError(
                    f"household {household.id} inventory references unknown food {lot.food_id}"
                )
        self.households[household.id] = household

    def add_inventory_lots(
        self, household_id: str, lots: Sequence[InventoryLot]
    ) -> None:
        """Append confirmed inventory lots to an in-memory household snapshot.

        The fixture files are never modified; confirmed photo lots are persisted
        separately and re-applied on startup by the application service.
        """
        household = self.household(household_id)
        if not lots:
            return
        for lot in lots:
            if lot.food_id not in self.foods:
                raise ValidationError(
                    f"household {household_id} inventory references unknown food {lot.food_id}"
                )
        self.households[household_id] = household.model_copy(
            update={"inventory": [*household.inventory, *lots]}
        )

    def recipe_allergens(self, recipe_id: str) -> frozenset[str]:
        return self.recipe(recipe_id).allergens(self.foods)

    def recipe_cost_cents(self, recipe_id: str, servings: float) -> int:
        return self.recipe(recipe_id).cost_cents(self.prices, servings)

    def recipe_nutrients_per_serving(self, recipe_id: str) -> Nutrients:
        return self.recipe(recipe_id).nutrients_per_serving(self.foods)


def _load_list(path: Path, model: type[Any]) -> list[Any]:
    if not path.exists():
        raise NotFoundError(f"fixture not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return TypeAdapter(list[model]).validate_python(payload)  # type: ignore[valid-type]
    except PydanticValidationError as exc:
        raise ValidationError(f"invalid fixture {path.name}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON {path.name}: {exc}") from exc


def default_fixture_dir() -> Path:
    """Repo-local fixtures for G1; packaged data moves later."""
    return Path(__file__).resolve().parents[3] / "data" / "fixtures"