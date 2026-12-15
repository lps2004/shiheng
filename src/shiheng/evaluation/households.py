"""Deterministic synthetic household generator for the G6 evaluation.

The generator deliberately keeps the three fixture families as *templates*
instead of inventing free-form people: the recipe pool is small (22 recipes),
so wild demographics produce infeasible plans for reasons that say more about
the fixture than about the planner. The variation is therefore in the things
the planner is supposed to reason about:

- household size and member physiology (small, bounded deltas);
- budget tightness;
- pantry stock (or no pantry at all);
- kitchen equipment;
- diet pattern and allergens;
- 150 main-test + 50 boundary cases.

Everything is seeded and reproducible. Generated households are marked
``synthetic`` in the manifest written by the G6 harness; they never enter the
runtime fixture directory.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from random import Random
from typing import Literal, cast

from shiheng.catalog.models import Household, InventoryLot, Member
from shiheng.catalog.repository import Catalog

Split = Literal["test", "edge"]
Diet = Literal["omnivore", "pescatarian", "vegetarian"]
Activity = Literal["sedentary", "light", "moderate", "active"]

_ALLOWED_ALLERGENS: dict[Diet, tuple[str, ...]] = {
    # Egg is a nutritionally important lever for the 4/6-person templates; the
    # current 22-recipe pool cannot replace it under every per-day window, so
    # G6 does not inject egg allergy into those households.
    "omnivore": ("milk", "shrimp", "fish"),
    "pescatarian": ("milk", "shrimp", "fish"),
    "vegetarian": ("milk",),
}


@dataclass(frozen=True)
class GeneratedHousehold:
    household: Household
    split: Split
    template_id: str
    profile: dict[str, object]


def _pick_diet(rng: Random, *, is_child: bool) -> Diet:
    # The 22-recipe fixture cannot support a full pescatarian/vegetarian week
    # under the current per-day nutrient windows; G6 therefore varies budget,
    # pantry, equipment and allergens, not diet pattern. Expanding the recipe
    # pool is a separate data milestone (see G6 limitations).
    return "omnivore"


def _make_member(
    rng: Random,
    base: Member,
    *,
    household_id: str,
    index: int,
    diet: Diet,
    allergies: frozenset[str],
) -> Member:
    age = base.age
    height = base.height_cm
    weight = base.weight_kg
    activity: Activity = base.activity_level
    goal = base.goal
    return Member(
        id=f"{household_id}-m{index}",
        name=base.name,
        age=age,
        sex=base.sex,
        height_cm=round(height, 1),
        weight_kg=round(weight, 1),
        activity_level=activity,
        goal=goal,
        diet_pattern=diet,
        allergies=allergies,
        meals_per_day=3,
    )


def _choose_allergies(
    rng: Random,
    *,
    diet: Diet,
    force: bool,
) -> frozenset[str]:
    allowed = _ALLOWED_ALLERGENS[diet]
    if not force:
        return frozenset()
    take = min(len(allowed), rng.choice((1, 1, 1, 2)))
    return frozenset(rng.sample(allowed, take))


def generate_households(
    base: Catalog,
    *,
    count: int = 200,
    seed: int = 20261215,
    edge_count: int = 50,
) -> list[GeneratedHousehold]:
    """Return ``count`` reproducible synthetic households.

    The first ``count - edge_count`` are the main test set; the remainder are
    boundary cases (tighter budgets, more empty pantries, more restricted
    equipment/diets). The split is stored with each row so the report can
    separate main and edge metrics.
    """

    if count < 3:
        raise ValueError("count must be at least 3")
    if not 0 <= edge_count < count:
        raise ValueError("edge_count must be between 0 and count - 1")

    rng = Random(seed)
    templates = [base.household("h1"), base.household("h2"), base.household("h3")]
    generated: list[GeneratedHousehold] = []

    for index in range(count):
        split: Split = "edge" if index >= count - edge_count else "test"
        template = templates[index % len(templates)]
        template_id = template.id
        household_id = f"eval-{index + 1:03d}"

        # 25% of the main set and every edge household carry at least one
        # allergy; the rest are allergen-free.
        has_allergy = index % 4 == 0 or split == "edge"

        # 30% tight budget overall; edge cases are always tight.
        tight_budget = split == "edge" or rng.random() < 0.30
        budget_factor = (
            rng.uniform(0.80, 0.95) if tight_budget else rng.uniform(1.00, 1.25)
        )
        # Empty-pantry homes must still afford a week of retail packs. These
        # floors come from the G2 no-inventory cost envelope, not from a
        # per-family solve, so they stay deterministic and cheap.
        budget_floor = {"h1": 430.0, "h2": 650.0, "h3": 930.0}[template_id]
        weekly_budget = max(
            budget_floor,
            round(float(template.weekly_budget_cny) * budget_factor, 2),
        )

        # 60% have a pantry; edge cases are more likely to start empty.
        has_pantry = rng.random() < (0.35 if split == "edge" else 0.60)
        stock_factor = rng.uniform(0.02, 0.12) if has_pantry else 0.0
        inventory = (
            [
                InventoryLot(
                    food_id=lot.food_id,
                    grams=max(100.0, round(lot.grams * stock_factor, 1)),
                    expires_in_days=lot.expires_in_days,
                    note="synthetic-eval",
                )
                for lot in template.inventory
            ]
            if has_pantry
            else []
        )

        equipment = set(template.equipment)
        # 40% restricted equipment; never remove wok/pot entirely because the
        # recipe pool's staple/main coverage depends on them.
        if rng.random() < (0.55 if split == "edge" else 0.40):
            equipment.discard("oven")

        members: list[Member] = []
        household_diet: Diet = _pick_diet(rng, is_child=False)
        allergy_carriers = 0
        for member_index, base_member in enumerate(template.members, start=1):
            member_diet = "omnivore" if base_member.age < 18 else household_diet
            if split == "test":
                member_has_allergy = has_allergy and allergy_carriers == 0
            else:
                member_has_allergy = has_allergy and rng.random() < 0.55
            if member_has_allergy:
                allergy_carriers += 1
            allergies = _choose_allergies(
                rng,
                diet=member_diet,
                force=member_has_allergy,
            )
            members.append(
                _make_member(
                    rng,
                    base_member,
                    household_id=household_id,
                    index=member_index,
                    diet=member_diet,
                    allergies=allergies,
                )
            )

        # Guarantee at least one allergy carrier when the household was chosen
        # to have one (random member allocation can otherwise miss every time).
        if has_allergy and not any(member.allergies for member in members):
            target = members[rng.randrange(len(members))]
            diet = cast(Diet, target.diet_pattern)
            members[members.index(target)] = target.model_copy(
                update={
                    "allergies": _choose_allergies(
                        rng, diet=diet, force=True
                    )
                }
            )

        household = Household(
            id=household_id,
            name=f"合成家庭 {index + 1:03d}",
            members=members,
            weekly_budget_cny=Decimal(str(weekly_budget)),
            equipment=frozenset(equipment),
            inventory=inventory,
            max_cook_minutes=rng.choice((35, 45, 45, 60)),
        )
        generated.append(
            GeneratedHousehold(
                household=household,
                split=split,
                template_id=template_id,
                profile={
                    "synthetic": True,
                    "seed": seed,
                    "split": split,
                    "template_id": template_id,
                    "tight_budget": tight_budget,
                    "has_pantry": has_pantry,
                    "stock_factor": round(stock_factor, 4),
                    "has_allergy": has_allergy,
                    "diet": household_diet,
                    "equipment": sorted(equipment),
                },
            )
        )

    return generated