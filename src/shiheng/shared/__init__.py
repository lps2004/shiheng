"""Shared primitives: IDs, errors, units."""

from shiheng.shared.errors import DomainError, InfeasibleError, NotFoundError, ValidationError
from shiheng.shared.ids import FoodId, HouseholdId, MemberId, PlanId, RecipeId

__all__ = [
    "DomainError",
    "FoodId",
    "HouseholdId",
    "InfeasibleError",
    "MemberId",
    "NotFoundError",
    "PlanId",
    "RecipeId",
    "ValidationError",
]