"""Stable identifier types.

Using NewType keeps runtime values as plain strings while making signatures
self-documenting. Validation of existence happens in the catalog/repository.
"""

from typing import NewType

FoodId = NewType("FoodId", str)
RecipeId = NewType("RecipeId", str)
MemberId = NewType("MemberId", str)
HouseholdId = NewType("HouseholdId", str)
PlanId = NewType("PlanId", str)