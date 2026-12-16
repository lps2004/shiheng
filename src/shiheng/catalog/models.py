"""Catalog domain models: foods, recipes, prices, households."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from shiheng.shared.units import per_100g, to_cents


class Nutrients(BaseModel):
    """Nutrients per 100 g edible portion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    energy_kcal: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    fiber_g: float = Field(default=0, ge=0)
    sodium_mg: float = Field(default=0, ge=0)
    calcium_mg: float = Field(default=0, ge=0)
    iron_mg: float = Field(default=0, ge=0)
    vitamin_c_mg: float = Field(default=0, ge=0)

    def for_grams(self, grams: float) -> Nutrients:
        return Nutrients(
            energy_kcal=per_100g(self.energy_kcal, grams),
            protein_g=per_100g(self.protein_g, grams),
            fat_g=per_100g(self.fat_g, grams),
            carbs_g=per_100g(self.carbs_g, grams),
            fiber_g=per_100g(self.fiber_g, grams),
            sodium_mg=per_100g(self.sodium_mg, grams),
            calcium_mg=per_100g(self.calcium_mg, grams),
            iron_mg=per_100g(self.iron_mg, grams),
            vitamin_c_mg=per_100g(self.vitamin_c_mg, grams),
        )

    def __add__(self, other: Nutrients) -> Nutrients:
        return Nutrients(
            energy_kcal=self.energy_kcal + other.energy_kcal,
            protein_g=self.protein_g + other.protein_g,
            fat_g=self.fat_g + other.fat_g,
            carbs_g=self.carbs_g + other.carbs_g,
            fiber_g=self.fiber_g + other.fiber_g,
            sodium_mg=self.sodium_mg + other.sodium_mg,
            calcium_mg=self.calcium_mg + other.calcium_mg,
            iron_mg=self.iron_mg + other.iron_mg,
            vitamin_c_mg=self.vitamin_c_mg + other.vitamin_c_mg,
        )

    def scaled(self, factor: float) -> Nutrients:
        return Nutrients(
            energy_kcal=self.energy_kcal * factor,
            protein_g=self.protein_g * factor,
            fat_g=self.fat_g * factor,
            carbs_g=self.carbs_g * factor,
            fiber_g=self.fiber_g * factor,
            sodium_mg=self.sodium_mg * factor,
            calcium_mg=self.calcium_mg * factor,
            iron_mg=self.iron_mg * factor,
            vitamin_c_mg=self.vitamin_c_mg * factor,
        )


class FoodItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    edible_portion: float = Field(default=1.0, gt=0, le=1.0)
    nutrients: Nutrients
    allergens: frozenset[str] = frozenset()
    source_id: str = Field(min_length=1)
    tags: frozenset[str] = frozenset()

    def nutrients_for_grams(self, grams: float) -> Nutrients:
        return self.nutrients.for_grams(grams * self.edible_portion)


class RecipeIngredient(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str = Field(min_length=1)
    grams: float = Field(gt=0)

    @field_validator("grams")
    @classmethod
    def _grams_reasonable(cls, value: float) -> float:
        if value > 5000:
            raise ValueError("single ingredient grams > 5000 is suspicious")
        return value


class Recipe(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    cuisine: Literal["chinese", "western"]
    slot: Literal["main", "side", "staple"]
    ingredients: list[RecipeIngredient] = Field(min_length=1)
    steps: list[str] = Field(min_length=2)
    equipment: frozenset[str] = frozenset()
    servings: int = Field(default=1, ge=1, le=8)
    time_minutes: int = Field(default=30, ge=1, le=240)
    cooking_yield: float = Field(default=0.9, gt=0, le=1.0)
    diet_tags: frozenset[str] = frozenset()
    tags: frozenset[str] = frozenset()

    def nutrients_per_serving(self, foods: dict[str, FoodItem]) -> Nutrients:
        total = Nutrients(
            energy_kcal=0,
            protein_g=0,
            fat_g=0,
            carbs_g=0,
        )
        for ingredient in self.ingredients:
            food = foods[ingredient.food_id]
            total = total + food.nutrients_for_grams(ingredient.grams)
        return total.scaled(1.0 / self.servings)

    def allergens(self, foods: dict[str, FoodItem]) -> frozenset[str]:
        result: set[str] = set()
        for ingredient in self.ingredients:
            result.update(foods[ingredient.food_id].allergens)
        return frozenset(result)

    def cost_cents(self, prices: dict[str, PriceEntry], servings: float) -> int:
        total = Decimal("0")
        for ingredient in self.ingredients:
            price = prices[ingredient.food_id]
            total += price.price_per_kg_cny * Decimal(str(ingredient.grams / 1000.0))
        return to_cents(total * Decimal(str(servings / self.servings)))


class PriceEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str = Field(min_length=1)
    price_per_kg_cny: Decimal = Field(gt=0)
    package_grams: float = Field(default=500, gt=0)
    supplier: str = "fixture"

    @property
    def pack_price_cents(self) -> int:
        """Price of one retail pack, rounded to cents."""
        return to_cents(
            self.price_per_kg_cny * Decimal(str(self.package_grams / 1000.0))
        )


class InventoryLot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str = Field(min_length=1)
    grams: float = Field(gt=0)
    expires_in_days: int = Field(default=7, ge=0)
    note: str = ""


class InventoryUse(BaseModel):
    """One lot consumed by FEFO (first-expire, first-out) allocation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    expires_in_days: int = Field(ge=0)
    grams: float = Field(ge=0)


class Member(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    age: int = Field(ge=1, le=120)
    sex: Literal["male", "female"]
    height_cm: float = Field(gt=50, lt=250)
    weight_kg: float = Field(gt=10, lt=300)
    activity_level: Literal["sedentary", "light", "moderate", "active"] = "moderate"
    goal: Literal["maintain", "lose", "gain"] = "maintain"
    diet_pattern: Literal["omnivore", "pescatarian", "vegetarian", "vegan"] = "omnivore"
    allergies: frozenset[str] = frozenset()
    meals_per_day: int = Field(default=3, ge=2, le=5)


class Household(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    members: list[Member] = Field(min_length=1, max_length=6)
    weekly_budget_cny: Decimal = Field(gt=0)
    currency: str = "CNY"
    equipment: frozenset[str] = frozenset()
    inventory: list[InventoryLot] = Field(default_factory=list)
    max_cook_minutes: int = Field(default=45, ge=5, le=240)

    @property
    def daily_budget_cents(self) -> int:
        return to_cents(self.weekly_budget_cny / Decimal(7))

    @property
    def weekly_budget_cents(self) -> int:
        return to_cents(self.weekly_budget_cny)

    @property
    def weekly_budget_with_tolerance_cents(self) -> int:
        """Weekly budget plus the 3% planning tolerance from the requirements."""
        return self.weekly_budget_cents * 103 // 100

    def available_grams(
        self,
        foods: dict[str, FoodItem],
        *,
        min_shelf_life_days: int = 0,
    ) -> dict[str, float]:
        """Available grams per food from lots with enough remaining shelf life.

        G1 uses a strict inventory model: only what is already in stock can be
        planned. G2 passes ``min_shelf_life_days=1`` so lots that expire before
        the first planned day do not enter the pool.
        """
        result: dict[str, float] = {food_id: 0.0 for food_id in foods}
        for lot in self.inventory:
            if lot.expires_in_days >= min_shelf_life_days:
                result[lot.food_id] = result.get(lot.food_id, 0.0) + lot.grams
        return result

    def allocate_inventory(
        self,
        food_id: str,
        grams: float,
        *,
        min_shelf_life_days: int = 1,
    ) -> tuple[InventoryUse, ...]:
        """Consume stock first-expire-first-out, up to ``grams``."""
        if grams <= 0:
            return ()
        lots = sorted(
            (
                lot
                for lot in self.inventory
                if lot.food_id == food_id and lot.expires_in_days >= min_shelf_life_days
            ),
            key=lambda lot: lot.expires_in_days,
        )
        remaining = grams
        uses: list[InventoryUse] = []
        for lot in lots:
            if remaining <= 1e-9:
                break
            take = min(lot.grams, remaining)
            uses.append(InventoryUse(expires_in_days=lot.expires_in_days, grams=round(take, 3)))
            remaining -= take
        return tuple(uses)