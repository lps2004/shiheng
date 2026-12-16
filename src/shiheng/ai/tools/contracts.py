"""MCP tool contracts for the deterministic household planning slice."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from shiheng.catalog.models import InventoryLot
from shiheng.planning.models import Plan

RecipeSlot = Literal["main", "side", "staple"]
RecipeCuisine = Literal["chinese", "western"]
McpToolName = Literal[
    "list_households",
    "search_recipes",
    "list_plans",
    "generate_plan",
    "replan_plan",
]
MCP_TOOL_NAMES: tuple[McpToolName, ...] = (
    "list_households",
    "search_recipes",
    "list_plans",
    "generate_plan",
    "replan_plan",
)


class HouseholdBrief(BaseModel):
    """Sanitized household view exposed to tools; no member names or health data."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    member_count: int = Field(ge=1)
    weekly_budget_cny: float = Field(ge=0)
    currency: str
    equipment: list[str]
    max_cook_minutes: int = Field(ge=1)
    inventory_lot_count: int = Field(ge=0)


class HouseholdListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    households: list[HouseholdBrief]
    count: int = Field(ge=0)


class RecipeBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    cuisine: RecipeCuisine
    slot: RecipeSlot
    time_minutes: int = Field(ge=1)
    servings: int = Field(ge=1)
    equipment: list[str]
    allergens: list[str]


class RecipeSearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(default=None, max_length=80)
    slot: RecipeSlot | None = None
    cuisine: RecipeCuisine | None = None
    max_time_minutes: int | None = Field(default=None, ge=1, le=240)
    exclude_allergens: list[str] = Field(default_factory=list, max_length=20)
    exclude_recipe_ids: list[str] = Field(default_factory=list, max_length=50)
    limit: int = Field(default=10, ge=1, le=50)


class RecipeSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipes: list[RecipeBrief]
    count: int = Field(ge=0)
    total_matched: int = Field(ge=0)
    truncated: bool


class PlanSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    household_id: str
    version: int = Field(ge=1)
    parent_plan_id: str | None
    status: str
    total_cost_cny: float = Field(ge=0)
    solve_ms: int = Field(ge=0)
    preference_revision: int | None
    created_at: datetime


class PlanListInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=20, ge=1, le=100)


class PlanListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plans: list[PlanSummaryView]
    count: int = Field(ge=0)


class GeneratePlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(min_length=1, max_length=64)
    time_limit_s: float | None = Field(default=None, ge=0.5, le=8.0)


class GeneratePlanResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: Plan
    verified: Literal[True] = True


class ReplanPlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(min_length=1, max_length=64)
    budget_cny: Decimal | None = Field(default=None, gt=0)
    add_allergies: dict[str, list[str]] = Field(default_factory=dict)
    inventory: list[InventoryLot] | None = None
    freeze_days: list[int] = Field(default_factory=list, max_length=7)
    time_limit_s: float | None = Field(default=None, ge=0.5, le=8.0)

    @field_validator("freeze_days")
    @classmethod
    def _freeze_days_in_week(cls, value: list[int]) -> list[int]:
        if any(day < 1 or day > 7 for day in value):
            raise ValueError("freeze_days must be between 1 and 7")
        return value


class ReplanPlanResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: Plan
    verified: Literal[True] = True


class ToolCallRecord(BaseModel):
    """Append-only audit record for one MCP tool invocation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    tool_name: McpToolName
    arguments: dict[str, Any]
    status: Literal["ok", "error"]
    error_code: str | None = None
    latency_ms: int = Field(ge=0)
    result_summary: dict[str, Any] | None = None
    created_at: datetime