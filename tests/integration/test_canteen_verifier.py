"""Canteen verifier tests: valid menu passes, seeded errors are all caught."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from shiheng.canteen.catalog import CanteenCatalog, load_canteen_catalog
from shiheng.canteen.models import CycleMenuDraft, CycleMenuEntry
from shiheng.canteen.report import build_canteen_report
from shiheng.canteen.solver import solve_cycle_menu
from shiheng.canteen.verifier import verify_cycle_menu


@pytest.fixture(scope="module")
def solved() -> tuple[CanteenCatalog, CycleMenuDraft]:
    catalog = load_canteen_catalog()
    result = solve_cycle_menu(
        catalog, time_limit_s=30, workers=8, stop_after_first_solution=True, objective=False
    )
    return catalog, result.draft


def _with_entries(draft: CycleMenuDraft, entries: list[CycleMenuEntry]) -> CycleMenuDraft:
    return draft.model_copy(update={"entries": tuple(entries)})


def _codes(catalog: CanteenCatalog, draft: CycleMenuDraft) -> set[str]:
    return {v.code for v in verify_cycle_menu(catalog, draft).violations}


def test_valid_menu_passes_verifier_and_report_is_consistent(
    solved: tuple[CanteenCatalog, CycleMenuDraft],
) -> None:
    catalog, draft = solved
    ver = verify_cycle_menu(catalog, draft)
    assert ver.passed, [v.code for v in ver.violations]
    assert ver.nutrition_checks == 28 * 3 * 9
    assert ver.nutrition_passed == ver.nutrition_checks
    assert ver.total_cost_cents <= catalog.canteen.total_budget_cents
    assert ver.packaging

    report = build_canteen_report(catalog, draft, verification=ver)
    assert report.status == "ok"
    assert report.consistent
    assert report.summary is not None
    assert report.summary.entries == len(draft.entries)
    assert len(report.menu) == 28
    assert len(report.nutrition_checks) == 756
    assert len(report.capacity) == 84
    assert all(check.passed for check in report.consistency_checks)


def test_seeded_errors_are_caught(solved: tuple[CanteenCatalog, CycleMenuDraft]) -> None:
    catalog, draft = solved
    entries = list(draft.entries)

    # 1. missing a meal
    without_lunch = [e for e in entries if not (e.day == 1 and e.meal == "lunch")]
    assert "INCOMPLETE_MEAL" in _codes(catalog, _with_entries(draft, without_lunch))

    # 2. duplicate dish in the same meal
    first = entries[0]
    assert "DUPLICATE_DISH" in _codes(catalog, _with_entries(draft, [*entries, first]))

    # 3. wrong servings
    bad_servings = [
        e.model_copy(update={"servings": e.servings + 1}) if i == 0 else e
        for i, e in enumerate(entries)
    ]
    assert "SERVINGS_MISMATCH" in _codes(catalog, _with_entries(draft, bad_servings))

    # 4. unknown dish
    bad_dish = [
        e.model_copy(update={"dish_id": "not-a-dish"}) if i == 0 else e
        for i, e in enumerate(entries)
    ]
    assert "UNKNOWN_DISH" in _codes(catalog, _with_entries(draft, bad_dish))

    # 5. wrong meal for a dish: move a lunch dish into breakfast
    lunch_entry = next(e for e in entries if e.meal == "lunch")
    moved = [
        e.model_copy(update={"meal": "breakfast"}) if e is lunch_entry else e
        for e in entries
    ]
    assert "DISH_WRONG_MEAL" in _codes(catalog, _with_entries(draft, moved))

    # 6. day out of range
    bad_day = [
        e.model_copy(update={"day": 29}) if i == 0 else e
        for i, e in enumerate(entries)
    ]
    assert "DAY_OUT_OF_RANGE" in _codes(catalog, _with_entries(draft, bad_day))

    # 7. budget exceeded (tighten the canteen budget)
    tight = replace(
        catalog,
        canteen=catalog.canteen.model_copy(
            update={
                "budget_per_meal_cny": {
                    "breakfast": Decimal("0.01"),
                    "lunch": Decimal("0.01"),
                    "dinner": Decimal("0.01"),
                },
                "total_budget_cny": Decimal("0.01"),
            }
        ),
    )
    tight_codes = _codes(tight, draft)
    assert "MEAL_BUDGET_EXCEEDED" in tight_codes
    assert "TOTAL_BUDGET_EXCEEDED" in tight_codes

    # 8. repetition exceeded (max once per week)
    rep = replace(
        catalog,
        canteen=catalog.canteen.model_copy(update={"max_dish_per_week": 1}),
    )
    assert "DISH_REPEAT_EXCEEDED" in _codes(rep, draft)

    # 9. capacity exceeded
    cap = replace(
        catalog,
        capacities={
            meal: capacity.model_copy(update={"max_servings_per_hour": 10})
            for meal, capacity in catalog.capacities.items()
        },
    )
    assert "CAPACITY_EXCEEDED" in _codes(cap, draft)


def test_cuisine_streak_is_caught(solved: tuple[CanteenCatalog, CycleMenuDraft]) -> None:
    catalog, draft = solved
    facts = catalog.facts()
    lunch_chinese = [
        d
        for d, f in facts.items()
        if f.cuisine == "chinese" and "lunch" in f.dish.meal_types
    ]
    mains = [d for d in lunch_chinese if facts[d].slot == "main"][:2]
    side = next(d for d in lunch_chinese if facts[d].slot == "side")
    staple = next(d for d in lunch_chinese if facts[d].slot == "staple")
    entries = [e for e in draft.entries if not (e.meal == "lunch" and 1 <= e.day <= 4)]
    for day in range(1, 5):
        for dish_id in [*mains, side, staple]:
            entries.append(
                CycleMenuEntry(
                    day=day,
                    meal="lunch",
                    slot=facts[dish_id].slot,
                    dish_id=dish_id,
                    servings=catalog.canteen.diner_count,
                )
            )
    assert "CUISINE_STREAK_EXCEEDED" in _codes(catalog, _with_entries(draft, entries))