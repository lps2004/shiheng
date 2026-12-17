"""Unit tests for the deterministic rule-based canteen baseline (FR-C-14/FR-E-12)."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

import pytest

from shiheng.canteen.baseline import (
    BASELINE_SOLVER,
    build_rule_baseline_draft,
)
from shiheng.canteen.catalog import CanteenCatalog, load_canteen_catalog
from shiheng.canteen.comparison import PRICE_SHOCKS, compare_drafts, shocked_menu_cost_cents
from shiheng.canteen.models import CycleMenuDraft
from shiheng.canteen.report import build_canteen_report
from shiheng.canteen.verifier import verify_cycle_menu


@pytest.fixture(scope="module")
def baseline() -> tuple[CanteenCatalog, CycleMenuDraft]:
    catalog = load_canteen_catalog()
    return catalog, build_rule_baseline_draft(catalog)


def test_rule_baseline_is_deterministic_without_solver(
    baseline: tuple[CanteenCatalog, CycleMenuDraft],
) -> None:
    catalog, draft = baseline
    second = build_rule_baseline_draft(catalog)
    assert draft.entries == second.entries
    assert draft.objective_millicents == second.objective_millicents
    assert draft.solver == BASELINE_SOLVER
    assert draft.solver.startswith("rule-")
    assert draft.solve_ms == 0
    assert draft.status == "feasible"
    assert draft.days == 28
    assert len(draft.entries) == 280
    assert len({entry.dish_id for entry in draft.entries}) == 32

    # The 7-day template repeats exactly across all four weeks.
    first_week = [
        (entry.meal, entry.slot, entry.dish_id, entry.servings)
        for entry in draft.entries
        if entry.day == 1
    ]
    for day in (8, 15, 22):
        assert first_week == [
            (entry.meal, entry.slot, entry.dish_id, entry.servings)
            for entry in draft.entries
            if entry.day == day
        ]


def test_rule_baseline_passes_independent_verifier_and_constraints(
    baseline: tuple[CanteenCatalog, CycleMenuDraft],
) -> None:
    catalog, draft = baseline
    verification = verify_cycle_menu(catalog, draft)
    assert verification.passed, [v.code for v in verification.violations]
    assert verification.violations == ()
    assert verification.nutrition_checks == 28 * 3 * 9
    assert verification.nutrition_passed == verification.nutrition_checks
    assert verification.cost_checks == 84
    assert verification.capacity_checks == 84
    assert verification.total_cost_cents == 35_926_272
    assert verification.total_cost_cents <= catalog.canteen.total_budget_cents

    for week in range(4):
        counts = Counter(
            entry.dish_id
            for entry in draft.entries
            if week * 7 + 1 <= entry.day <= week * 7 + 7
        )
        assert max(counts.values()) <= catalog.canteen.max_dish_per_week

    for meal in catalog.canteen.meals:
        for cuisine in ("chinese", "western"):
            longest = 0
            streak = 0
            for day in range(1, 29):
                cuisines = {
                    catalog.recipes[catalog.dishes[entry.dish_id].recipe_id].cuisine
                    for entry in draft.entries
                    if entry.day == day and entry.meal == meal
                }
                if cuisines == {cuisine}:
                    streak += 1
                    longest = max(longest, streak)
                else:
                    streak = 0
            assert longest <= catalog.canteen.max_cuisine_streak_days


def test_comparison_of_baseline_with_itself_is_zero_and_fair(
    baseline: tuple[CanteenCatalog, CycleMenuDraft],
) -> None:
    catalog, draft = baseline
    comparison = compare_drafts(catalog, draft)
    assert comparison.delta_cents == 0
    assert comparison.savings_pct == 0.0
    assert comparison.baseline_method == BASELINE_SOLVER
    assert comparison.baseline.objective_mode == "rule"
    assert comparison.candidate.objective_mode == "feasible"
    assert comparison.candidate.verified is True
    assert comparison.baseline.verified is True
    assert comparison.fairness.both_independently_verified is True
    assert comparison.fairness.nutrition_equivalent is True
    assert comparison.fairness.same_parameter_snapshot is True
    assert comparison.fairness.same_meal_rules is True
    assert comparison.fairness.same_budget_limits is True
    assert comparison.fairness.same_capacity_labor_limits is True
    assert comparison.fairness.same_repetition_cuisine_rules is True
    assert len(comparison.sensitivity) == len(PRICE_SHOCKS) == 5
    assert all(row.delta_cents == 0 for row in comparison.sensitivity)
    assert all(row.nutrition_unchanged for row in comparison.sensitivity)
    assert comparison.sensitivity_min_savings_pct == 0.0
    assert comparison.sensitivity_max_savings_pct == 0.0
    assert any("feasibility mode" in caveat for caveat in comparison.caveats)


def test_sensitivity_shock_unit_factor_matches_independent_verifier(
    baseline: tuple[CanteenCatalog, CycleMenuDraft],
) -> None:
    catalog, draft = baseline
    verification = verify_cycle_menu(catalog, draft)
    unit_shock = PRICE_SHOCKS[0].__class__(
        name="unit",
        description="Unit multiplier",
        scope="all",
        factor=Decimal("1"),
    )
    assert (
        shocked_menu_cost_cents(catalog, draft, unit_shock)
        == verification.total_cost_cents
    )
    all_plus = shocked_menu_cost_cents(catalog, draft, PRICE_SHOCKS[0])
    protein_plus = shocked_menu_cost_cents(catalog, draft, PRICE_SHOCKS[2])
    assert all_plus > verification.total_cost_cents
    assert protein_plus > verification.total_cost_cents
    # Per-dish millicent rounding can differ from multiplying the rounded total.
    assert abs(all_plus - round(verification.total_cost_cents * 1.05)) <= 100


def test_report_comparison_validation_and_legacy_objective_mode(
    baseline: tuple[CanteenCatalog, CycleMenuDraft],
) -> None:
    catalog, draft = baseline
    from shiheng.canteen.comparison import compare_report_with_baseline
    from shiheng.canteen.models import CanteenReport
    from shiheng.shared.errors import ValidationError

    report = build_canteen_report(catalog, draft)
    assert report.objective_mode == "feasible"
    comparison = compare_report_with_baseline(catalog, report)
    assert comparison.report_id == report.id
    assert comparison.fairness.same_parameter_snapshot is True
    assert comparison.candidate.source == "persisted_report"

    bad_status = report.model_copy(
        update={"status": "infeasible", "consistent": False, "summary": None}
    )
    with pytest.raises(ValidationError, match="consistent ok"):
        compare_report_with_baseline(catalog, bad_status)

    assert report.parameters is not None
    modified_params = report.parameters.model_copy(
        update={"total_budget_cny": Decimal("360000.00")}
    )
    bad_params = report.model_copy(update={"parameters": modified_params})
    with pytest.raises(ValidationError, match="fixture-identical"):
        compare_report_with_baseline(catalog, bad_params)

    assert report.summary is not None
    bad_summary = report.model_copy(
        update={
            "summary": report.summary.model_copy(
                update={"total_cost_cents": report.summary.total_cost_cents + 1}
            )
        }
    )
    with pytest.raises(ValidationError, match="summary or fails independent"):
        compare_report_with_baseline(catalog, bad_summary)

    legacy_payload = report.model_dump()
    legacy_payload.pop("objective_mode")
    loaded = CanteenReport.model_validate(legacy_payload)
    assert loaded.objective_mode == "feasible"