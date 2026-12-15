"""Plan versioning and readable diffs.

G2 only stores the diff calculation; persistence comes with the API/DB layer.
The important invariant is that a revision never mutates the previous plan.
"""

from __future__ import annotations

from shiheng.planning.models import (
    MEALS,
    SLOTS,
    MealType,
    Plan,
    PlanChange,
    PlanDiff,
    SlotType,
)


def _recipe_map(plan: Plan) -> dict[tuple[int, MealType, SlotType], str]:
    return {
        (day.day, item.meal, item.slot): item.recipe_id
        for day in plan.days
        for item in day.items
    }


def diff_plans(old: Plan, new: Plan) -> PlanDiff:
    """Return a deterministic slot-by-slot diff between two plans."""
    if old.household_id != new.household_id:
        raise ValueError("cannot diff plans for different households")
    before = _recipe_map(old)
    after = _recipe_map(new)
    changes: list[PlanChange] = []
    for key in sorted(set(before) | set(after)):
        day, meal, slot = key
        if meal not in MEALS or slot not in SLOTS:
            continue
        old_recipe = before.get(key)
        new_recipe = after.get(key)
        if old_recipe == new_recipe:
            continue
        changes.append(
            PlanChange(
                day=day,
                meal=meal,
                slot=slot,
                old_recipe_id=old_recipe,
                new_recipe_id=new_recipe,
            )
        )
    return PlanDiff(
        from_version=old.version,
        to_version=new.version,
        changes=tuple(changes),
        cost_delta_cents=new.total_cost_cents - old.total_cost_cents,
    )


def as_next_revision(old: Plan, new: Plan) -> Plan:
    """Attach version metadata to a newly solved plan without mutating ``old``."""
    return new.model_copy(
        update={
            "version": old.version + 1,
            "parent_plan_id": old.id,
        }
    )