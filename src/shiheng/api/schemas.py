"""Request/response schemas. Domain models stay free of HTTP concerns."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shiheng.catalog.models import InventoryLot, Member
from shiheng.planning.models import Plan


class GeneratePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(min_length=1)
    time_limit_s: float | None = Field(default=None, ge=0.5, le=8.0)


class ReplanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_cny: Decimal | None = Field(default=None, gt=0)
    add_allergies: dict[str, list[str]] = Field(default_factory=dict)
    inventory: list[InventoryLot] | None = None
    freeze_days: list[int] = Field(default_factory=list, max_length=7)
    time_limit_s: float | None = Field(default=None, ge=0.5, le=8.0)


class PlanEnvelope(BaseModel):
    plan: Plan
    verified: Literal[True] = True


class PlanSummary(BaseModel):
    id: str
    household_id: str
    version: int
    parent_plan_id: str | None
    status: str
    total_cost_cny: float
    solve_ms: int
    created_at: datetime


class HouseholdSummary(BaseModel):
    id: str
    name: str
    members: int
    weekly_budget_cny: float
    inventory_lots: int


class HouseholdDetail(BaseModel):
    id: str
    name: str
    members: list[Member]
    weekly_budget_cny: float
    currency: str
    equipment: list[str]
    inventory: list[InventoryLot]
    max_cook_minutes: int


class RecipeSummary(BaseModel):
    id: str
    name: str
    cuisine: str
    slot: str
    time_minutes: int
    servings: int
    equipment: list[str]
    allergens: list[str]


def summarize_plan(plan: Plan) -> PlanSummary:
    return PlanSummary(
        id=plan.id,
        household_id=plan.household_id,
        version=plan.version,
        parent_plan_id=plan.parent_plan_id,
        status=plan.status,
        total_cost_cny=plan.total_cost_cny,
        solve_ms=plan.solve_ms,
        created_at=plan.created_at,
    )