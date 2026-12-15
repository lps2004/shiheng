"""Catalog endpoints backed by the read-only fixture catalog."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from shiheng.api.deps import get_catalog
from shiheng.api.schemas import HouseholdDetail, HouseholdSummary, RecipeSummary
from shiheng.catalog.models import Household
from shiheng.catalog.repository import Catalog

router = APIRouter(prefix="/api/v1", tags=["catalog"])


def _summary(household: Household) -> HouseholdSummary:
    return HouseholdSummary(
        id=household.id,
        name=household.name,
        members=len(household.members),
        weekly_budget_cny=float(household.weekly_budget_cny),
        inventory_lots=len(household.inventory),
    )


@router.get("/households", response_model=list[HouseholdSummary])
def list_households(
    catalog: Annotated[Catalog, Depends(get_catalog)],
) -> list[HouseholdSummary]:
    return [_summary(h) for h in sorted(catalog.households.values(), key=lambda x: x.id)]


@router.get("/households/{household_id}", response_model=HouseholdDetail)
def get_household(
    household_id: str,
    catalog: Annotated[Catalog, Depends(get_catalog)],
) -> HouseholdDetail:
    household = catalog.household(household_id)
    return HouseholdDetail(
        id=household.id,
        name=household.name,
        members=list(household.members),
        weekly_budget_cny=float(household.weekly_budget_cny),
        currency=household.currency,
        equipment=sorted(household.equipment),
        inventory=list(household.inventory),
        max_cook_minutes=household.max_cook_minutes,
    )


@router.get("/recipes", response_model=list[RecipeSummary])
def list_recipes(
    catalog: Annotated[Catalog, Depends(get_catalog)],
) -> list[RecipeSummary]:
    return [
        RecipeSummary(
            id=recipe.id,
            name=recipe.name,
            cuisine=recipe.cuisine,
            slot=recipe.slot,
            time_minutes=recipe.time_minutes,
            servings=recipe.servings,
            equipment=sorted(recipe.equipment),
            allergens=sorted(recipe.allergens(catalog.foods)),
        )
        for recipe in sorted(catalog.recipes.values(), key=lambda x: x.id)
    ]