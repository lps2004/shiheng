"""G2-2 replanning: budget, allergies, inventory, and frozen days.

A replan never mutates the previous plan. It solves a modified household under
the same hard-constraint kernel, then attaches version metadata.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from shiheng.catalog.models import Household, InventoryLot, Member
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan, PlanDay
from shiheng.planning.revisions import as_next_revision
from shiheng.planning.solver import plan_week


def _catalog_with_household(catalog: Catalog, household: Household) -> Catalog:
    households = [
        household if existing.id == household.id else existing
        for existing in catalog.households.values()
    ]
    return Catalog(
        foods=list(catalog.foods.values()),
        recipes=list(catalog.recipes.values()),
        prices=list(catalog.prices.values()),
        households=households,
    )


def replan_week(
    catalog: Catalog,
    base_plan: Plan,
    *,
    budget_cny: Decimal | float | None = None,
    add_allergies: dict[str, frozenset[str]] | None = None,
    inventory: list[InventoryLot] | None = None,
    freeze_days: tuple[int, ...] = (),
    time_limit_s: float = 5.0,
    workers: int = 1,
    exclude_recipe_ids: frozenset[str] = frozenset(),
    preference_weights: Mapping[str, float] | None = None,
    preference_unit_cents: int = 50,
) -> Plan:
    """Re-solve a seven-day plan with one or more household changes.

    ``freeze_days`` keeps the exact recipe choices from ``base_plan`` for those
    days; the solver may still change other days. A fixed recipe that is no
    longer a candidate (e.g. new allergy) raises ``FIXED_DAY_INVALID``.
    """
    household = catalog.household(base_plan.household_id)
    if len(base_plan.days) != 7:
        raise ValueError("replan_week expects a seven-day base plan")

    allergies = add_allergies or {}
    members: list[Member] = [
        member.model_copy(
            update={
                "allergies": member.allergies | allergies.get(member.id, frozenset())
            }
        )
        for member in household.members
    ]
    updates: dict[str, object] = {"members": members}
    if budget_cny is not None:
        updates["weekly_budget_cny"] = Decimal(str(budget_cny))
    if inventory is not None:
        updates["inventory"] = inventory
    modified = household.model_copy(update=updates)
    modified_catalog = _catalog_with_household(catalog, modified)

    fixed: dict[int, PlanDay] = {}
    for day in freeze_days:
        if day < 1 or day > len(base_plan.days):
            raise ValueError(f"freeze day {day} outside 1..{len(base_plan.days)}")
        fixed[day] = base_plan.days[day - 1]

    new_plan = plan_week(
        modified_catalog,
        base_plan.household_id,
        time_limit_s=time_limit_s,
        workers=workers,
        fixed_days=fixed,
        exclude_recipe_ids=exclude_recipe_ids,
        preference_weights=preference_weights,
        preference_unit_cents=preference_unit_cents,
    )
    return as_next_revision(base_plan, new_plan)