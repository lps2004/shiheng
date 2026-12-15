"""Plan models shared by solver, verifier, and evaluation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MealType = Literal["breakfast", "lunch", "dinner"]
SlotType = Literal["main", "side", "staple"]

MEALS: tuple[MealType, ...] = ("breakfast", "lunch", "dinner")
SLOTS: tuple[SlotType, ...] = ("main", "side", "staple")


class PlanItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    meal: MealType
    slot: SlotType
    recipe_id: str = Field(min_length=1)
    servings: float = Field(gt=0)
    cost_cents: int = Field(ge=0)


class PlanDay(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int = Field(ge=1, le=28)
    items: list[PlanItem] = Field(min_length=1)

    def item(self, meal: MealType, slot: SlotType) -> PlanItem | None:
        for item in self.items:
            if item.meal == meal and item.slot == slot:
                return item
        return None


class Plan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    household_id: str = Field(min_length=1)
    days: list[PlanDay] = Field(min_length=1)
    status: Literal["optimal", "feasible"]
    total_cost_cents: int = Field(ge=0)
    solve_ms: int = Field(ge=0)
    solver: str = "ortools-cp-sat"
    solver_version: str = "fixture"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def total_cost_cny(self) -> float:
        return self.total_cost_cents / 100.0


class ExcludedRecipe(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recipe_id: str
    reasons: tuple[str, ...]


class CandidateSet(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    household_id: str
    portion_units: float
    by_meal_slot: dict[str, tuple[str, ...]]
    excluded: tuple[ExcludedRecipe, ...] = ()

    def key(self, meal: MealType, slot: SlotType) -> str:
        return f"{meal}:{slot}"

    def candidates(self, meal: MealType, slot: SlotType) -> tuple[str, ...]:
        return self.by_meal_slot.get(self.key(meal, slot), ())

    def empty_slots(self) -> list[str]:
        return [key for key, values in self.by_meal_slot.items() if not values]