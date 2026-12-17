"""FR-C-14 / FR-E-12 baseline comparison and price sensitivity analysis.

Compares a verified candidate menu (usually a persisted canteen report) with
the deterministic rule baseline from :mod:`shiheng.canteen.baseline` on the
same fixture catalog.  Both menus are independently verified by
:mod:`shiheng.canteen.verifier`; the comparison reports the cost gap, explicit
fairness checks, and price-only sensitivity rows that re-price the fixed
menus under deterministic ingredient price shocks.

Scope and claims:
- "Nutrition equivalent" means both menus satisfy the same per-meal nutrient
  windows on the same standards (all checks pass), not identical nutrient
  totals inside those windows.
- Sensitivity re-prices the fixed menus only; it does not re-optimize them.
- Only a candidate report generated with the cost objective supports a
  cost-minimization claim; feasibility-mode reports are compared honestly but
  their gap is incidental.
- Fixture experiment only; this is not a real canteen or human-menu trial.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from shiheng.canteen.adjustments import snapshot_from_catalog
from shiheng.canteen.baseline import (
    BASELINE_DESCRIPTION,
    BASELINE_SOLVER,
    build_rule_baseline_draft,
)
from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    CanteenReport,
    CycleMenuDraft,
    CycleMenuEntry,
)
from shiheng.canteen.verifier import CanteenVerification, verify_cycle_menu
from shiheng.shared.errors import ValidationError


@dataclass(frozen=True)
class PriceShock:
    """One deterministic price-only sensitivity scenario."""

    name: str
    description: str
    scope: str
    factor: Decimal


PRICE_SHOCKS: tuple[PriceShock, ...] = (
    PriceShock(
        name="all_plus_5pct",
        description="All food prices +5%",
        scope="all",
        factor=Decimal("1.05"),
    ),
    PriceShock(
        name="all_minus_5pct",
        description="All food prices -5%",
        scope="all",
        factor=Decimal("0.95"),
    ),
    PriceShock(
        name="protein_plus_10pct",
        description="Protein-category food prices +10%",
        scope="protein",
        factor=Decimal("1.10"),
    ),
    PriceShock(
        name="vegetable_plus_10pct",
        description="Vegetable-category food prices +10%",
        scope="vegetable",
        factor=Decimal("1.10"),
    ),
    PriceShock(
        name="grain_plus_10pct",
        description="Grain-category food prices +10%",
        scope="grain",
        factor=Decimal("1.10"),
    ),
)

_MENU_RULE_CODES = frozenset(
    {
        "INCOMPLETE_DAYS",
        "INCOMPLETE_MEAL",
        "DAY_OUT_OF_RANGE",
        "UNKNOWN_DISH",
        "DISH_WRONG_MEAL",
        "SLOT_MISMATCH",
        "SERVINGS_MISMATCH",
        "DUPLICATE_DISH",
        "MEAL_DISH_COUNT",
        "MEAL_REQUIRED_SLOT",
    }
)
_BUDGET_CODES = frozenset({"MEAL_BUDGET_EXCEEDED", "TOTAL_BUDGET_EXCEEDED"})
_CAPACITY_CODES = frozenset({"CAPACITY_EXCEEDED", "LABOR_EXCEEDED"})
_VARIETY_CODES = frozenset({"DISH_REPEAT_EXCEEDED", "CUISINE_STREAK_EXCEEDED"})


class MenuCostProfile(BaseModel):
    """Cost/nutrition summary for one independently verified menu."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    objective_mode: Literal["feasible", "cost", "rule"]
    total_cost_cents: int
    total_budget_cents: int
    budget_utilization: float
    per_diner_day_cost_cents: int
    nutrition_checks: int
    nutrition_passed: int
    nutrition_pass_rate: float
    verified: bool
    violation_count: int
    cost_checks: int
    capacity_checks: int
    entries: int
    unique_dishes: int


class FairnessView(BaseModel):
    """Explicit fairness checks for candidate vs baseline on one fixture."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    same_fixture_catalog: bool
    same_parameter_snapshot: bool
    same_meal_rules: bool
    same_nutrition_standards: bool
    same_budget_limits: bool
    same_capacity_labor_limits: bool
    same_repetition_cuisine_rules: bool
    same_diner_count_days: bool
    both_independently_verified: bool
    nutrition_equivalent: bool


class PriceSensitivityRow(BaseModel):
    """One price-shock row computed by re-pricing the two fixed menus."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario: str
    description: str
    scope: str
    factor: float
    candidate_cost_cents: int
    baseline_cost_cents: int
    delta_cents: int
    savings_pct: float
    candidate_nutrition_pass_rate: float
    baseline_nutrition_pass_rate: float
    nutrition_unchanged: bool


class CanteenBaselineComparison(BaseModel):
    """Public result for the FR-C-14 / FR-E-12 comparison."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    report_id: str | None = None
    canteen_id: str
    data_version: str
    synthetic: bool
    baseline_method: str
    baseline_description: str
    candidate: MenuCostProfile
    baseline: MenuCostProfile
    delta_cents: int
    savings_pct: float
    fairness: FairnessView
    sensitivity: list[PriceSensitivityRow]
    sensitivity_min_savings_pct: float
    sensitivity_max_savings_pct: float
    caveats: list[str]


def _savings_pct(delta_cents: int, baseline_cost_cents: int) -> float:
    if baseline_cost_cents <= 0:
        return 0.0
    return round(delta_cents / baseline_cost_cents * 100, 4)


def _profile(
    catalog: CanteenCatalog,
    draft: CycleMenuDraft,
    verification: CanteenVerification,
    *,
    source: str,
    objective_mode: Literal["feasible", "cost", "rule"],
) -> MenuCostProfile:
    canteen = catalog.canteen
    budget_cents = canteen.total_budget_cents
    return MenuCostProfile(
        source=source,
        objective_mode=objective_mode,
        total_cost_cents=verification.total_cost_cents,
        total_budget_cents=budget_cents,
        budget_utilization=round(
            verification.total_cost_millicents / 1000 / budget_cents, 4
        ),
        per_diner_day_cost_cents=round(
            verification.total_cost_millicents
            / 1000
            / canteen.diner_count
            / canteen.days
        ),
        nutrition_checks=verification.nutrition_checks,
        nutrition_passed=verification.nutrition_passed,
        nutrition_pass_rate=round(
            verification.nutrition_passed / verification.nutrition_checks, 4
        )
        if verification.nutrition_checks
        else 0.0,
        verified=verification.passed,
        violation_count=len(verification.violations),
        cost_checks=verification.cost_checks,
        capacity_checks=verification.capacity_checks,
        entries=len(draft.entries),
        unique_dishes=len({entry.dish_id for entry in draft.entries}),
    )


def _fairness(
    catalog: CanteenCatalog,
    candidate: CycleMenuDraft,
    baseline: CycleMenuDraft,
    candidate_verification: CanteenVerification,
    baseline_verification: CanteenVerification,
    *,
    same_parameter_snapshot: bool,
) -> FairnessView:
    canteen = catalog.canteen
    candidate_codes = {v.code for v in candidate_verification.violations}
    baseline_codes = {v.code for v in baseline_verification.violations}
    servings_days_ok = (
        candidate.days == canteen.days
        and baseline.days == canteen.days
        and candidate.canteen_id == canteen.id
        and baseline.canteen_id == canteen.id
        and all(e.servings == canteen.diner_count for e in candidate.entries)
        and all(e.servings == canteen.diner_count for e in baseline.entries)
    )
    nutrition_equivalent = (
        candidate_verification.nutrition_checks > 0
        and candidate_verification.nutrition_checks
        == baseline_verification.nutrition_checks
        and candidate_verification.nutrition_passed
        == candidate_verification.nutrition_checks
        and baseline_verification.nutrition_passed
        == baseline_verification.nutrition_checks
    )
    return FairnessView(
        same_fixture_catalog=candidate.canteen_id == baseline.canteen_id == canteen.id,
        same_parameter_snapshot=same_parameter_snapshot,
        same_meal_rules=servings_days_ok
        and not (candidate_codes & _MENU_RULE_CODES)
        and not (baseline_codes & _MENU_RULE_CODES),
        same_nutrition_standards=nutrition_equivalent,
        same_budget_limits=not (candidate_codes & _BUDGET_CODES)
        and not (baseline_codes & _BUDGET_CODES),
        same_capacity_labor_limits=not (candidate_codes & _CAPACITY_CODES)
        and not (baseline_codes & _CAPACITY_CODES),
        same_repetition_cuisine_rules=not (candidate_codes & _VARIETY_CODES)
        and not (baseline_codes & _VARIETY_CODES),
        same_diner_count_days=servings_days_ok,
        both_independently_verified=candidate_verification.passed
        and baseline_verification.passed,
        nutrition_equivalent=nutrition_equivalent,
    )


def shocked_menu_cost_cents(
    catalog: CanteenCatalog,
    draft: CycleMenuDraft,
    shock: PriceShock,
) -> int:
    """Re-price a fixed menu under one ingredient price shock.

    Uses the same per-serving formula and millicent rounding as the solver and
    verifier, applying ``shock.factor`` to all foods (scope ``all``) or to
    foods in ``shock.scope`` category.  Dishes and nutrition are unchanged.
    """
    recipe_cost_cache: dict[str, int] = {}

    def recipe_cost_millicents(recipe_id: str) -> int:
        cached = recipe_cost_cache.get(recipe_id)
        if cached is not None:
            return cached
        recipe = catalog.recipes[recipe_id]
        total = Decimal("0")
        for ingredient in recipe.ingredients:
            price = catalog.prices[ingredient.food_id]
            in_scope = (
                shock.scope == "all"
                or catalog.foods[ingredient.food_id].category == shock.scope
            )
            multiplier = shock.factor if in_scope else Decimal("1")
            total += (
                price.price_per_kg_cny
                * Decimal(str(ingredient.grams / 1000.0))
                * multiplier
            )
        per_serving = total / Decimal(recipe.servings)
        value = int((per_serving * Decimal(100_000)).to_integral_value())
        recipe_cost_cache[recipe_id] = value
        return value

    total_millicents = sum(
        recipe_cost_millicents(catalog.dishes[entry.dish_id].recipe_id)
        * entry.servings
        for entry in draft.entries
    )
    return round(total_millicents / 1000)


def compare_drafts(
    catalog: CanteenCatalog,
    candidate: CycleMenuDraft,
    *,
    candidate_source: str = "candidate",
    candidate_objective_mode: Literal["feasible", "cost"] = "feasible",
    baseline: CycleMenuDraft | None = None,
    report_id: str | None = None,
    same_parameter_snapshot: bool = True,
) -> CanteenBaselineComparison:
    """Compare a draft with the deterministic rule baseline on one catalog."""
    baseline_draft = baseline or build_rule_baseline_draft(catalog)
    candidate_verification = verify_cycle_menu(catalog, candidate)
    baseline_verification = verify_cycle_menu(catalog, baseline_draft)
    candidate_profile = _profile(
        catalog,
        candidate,
        candidate_verification,
        source=candidate_source,
        objective_mode=candidate_objective_mode,
    )
    baseline_profile = _profile(
        catalog,
        baseline_draft,
        baseline_verification,
        source="rule_baseline",
        objective_mode="rule",
    )
    delta_cents = baseline_profile.total_cost_cents - candidate_profile.total_cost_cents
    savings_pct = _savings_pct(delta_cents, baseline_profile.total_cost_cents)
    fairness = _fairness(
        catalog,
        candidate,
        baseline_draft,
        candidate_verification,
        baseline_verification,
        same_parameter_snapshot=same_parameter_snapshot,
    )
    sensitivity_rows: list[PriceSensitivityRow] = []
    for shock in PRICE_SHOCKS:
        candidate_cost = shocked_menu_cost_cents(catalog, candidate, shock)
        baseline_cost = shocked_menu_cost_cents(catalog, baseline_draft, shock)
        row_delta = baseline_cost - candidate_cost
        sensitivity_rows.append(
            PriceSensitivityRow(
                scenario=shock.name,
                description=shock.description,
                scope=shock.scope,
                factor=float(shock.factor),
                candidate_cost_cents=candidate_cost,
                baseline_cost_cents=baseline_cost,
                delta_cents=row_delta,
                savings_pct=_savings_pct(row_delta, baseline_cost),
                candidate_nutrition_pass_rate=candidate_profile.nutrition_pass_rate,
                baseline_nutrition_pass_rate=baseline_profile.nutrition_pass_rate,
                nutrition_unchanged=(
                    candidate_profile.nutrition_pass_rate == 1.0
                    and baseline_profile.nutrition_pass_rate == 1.0
                ),
            )
        )
    sensitivity_savings = [row.savings_pct for row in sensitivity_rows]
    caveats = [
        (
            "Synthetic fixture comparison: the rule baseline is a deterministic 7-day "
            "cyclic heuristic over the same fixture catalog, not a real canteen or "
            "human menu and not a field experiment."
        ),
        (
            "Nutrition equivalence means both menus pass the same per-meal nutrient "
            "windows (all checks pass on identical standards), not identical nutrient "
            "totals within those windows."
        ),
        (
            "Costs are fixture ingredient costs per serving multiplied by diner count; "
            "packaging purchase rounding differences are excluded from this comparison."
        ),
        (
            "Sensitivity rows re-price the fixed menus only and do not re-solve or "
            "re-optimize them; price shocks do not change dishes or nutrition."
        ),
    ]
    if candidate_objective_mode == "cost":
        caveats.append(
            "Candidate report used the CP-SAT cost objective with the configured time "
            "limit; see solver_status on the report before claiming global optimality."
        )
    else:
        caveats.append(
            "Candidate report was generated in feasibility mode (no cost objective); "
            "any gap versus the baseline is incidental, not a cost-minimization claim. "
            "Generate with objective=cost for a cost-reduction comparison."
        )
    return CanteenBaselineComparison(
        report_id=report_id,
        canteen_id=catalog.canteen.id,
        data_version=catalog.canteen.data_version,
        synthetic=catalog.canteen.synthetic,
        baseline_method=BASELINE_SOLVER,
        baseline_description=BASELINE_DESCRIPTION,
        candidate=candidate_profile,
        baseline=baseline_profile,
        delta_cents=delta_cents,
        savings_pct=savings_pct,
        fairness=fairness,
        sensitivity=sensitivity_rows,
        sensitivity_min_savings_pct=min(sensitivity_savings) if sensitivity_savings else 0.0,
        sensitivity_max_savings_pct=max(sensitivity_savings) if sensitivity_savings else 0.0,
        caveats=caveats,
    )


def report_to_draft(catalog: CanteenCatalog, report: CanteenReport) -> CycleMenuDraft:
    """Reconstruct the menu draft from a persisted report's read-only menu."""
    entries: list[CycleMenuEntry] = []
    for day_view in report.menu:
        for meal_view in day_view.meals:
            for dish in meal_view.dishes:
                entries.append(
                    CycleMenuEntry(
                        day=day_view.day,
                        meal=meal_view.meal,
                        slot=dish.slot,
                        dish_id=dish.dish_id,
                        servings=dish.servings,
                    )
                )
    status: Literal["optimal", "feasible"] = (
        "optimal" if report.solver_status == "optimal" else "feasible"
    )
    return CycleMenuDraft(
        id=f"report-{report.id}",
        canteen_id=catalog.canteen.id,
        start_date=report.created_at.date(),
        days=len(report.menu),
        entries=tuple(entries),
        status=status,
        solve_ms=report.solve_ms,
        solver="persisted-report",
        solver_version=report.report_version,
        objective_millicents=report.objective_millicents,
        created_at=report.created_at,
    )


def compare_report_with_baseline(
    catalog: CanteenCatalog,
    report: CanteenReport,
) -> CanteenBaselineComparison:
    """Compare one persisted report with the rule baseline fairly.

    Rejects reports that are not consistent ``ok`` reports and reports whose
    stored parameter snapshot differs from the current fixture catalog
    (e.g. recalculation with adjusted budget/standards/capacities); otherwise
    the baseline would not face identical constraints.
    """
    if report.status != "ok" or not report.consistent or report.summary is None:
        raise ValidationError(
            "only consistent ok canteen reports can be baseline-compared"
        )
    if report.canteen_id != catalog.canteen.id:
        raise ValidationError(
            f"report canteen {report.canteen_id} does not match fixture catalog "
            f"{catalog.canteen.id}"
        )
    if not report.menu:
        raise ValidationError("canteen report has no menu to compare")
    fixture_snapshot = snapshot_from_catalog(catalog)
    if report.parameters is not None and report.parameters != fixture_snapshot:
        raise ValidationError(
            "baseline comparison requires fixture-identical parameters; reports "
            "recalculated with adjusted budget, standards or capacities cannot be "
            "fairly compared with the fixture rule baseline"
        )

    candidate = report_to_draft(catalog, report)
    candidate_verification = verify_cycle_menu(catalog, candidate)
    summary = report.summary
    if (
        not candidate_verification.passed
        or candidate_verification.total_cost_cents != summary.total_cost_cents
        or candidate_verification.nutrition_checks != summary.nutrition_checks
        or candidate_verification.nutrition_passed != summary.nutrition_passed
    ):
        raise ValidationError(
            "persisted report menu does not match its summary or fails independent "
            "verification against the current fixture"
        )
    baseline = build_rule_baseline_draft(catalog)
    return compare_drafts(
        catalog,
        candidate,
        candidate_source="persisted_report",
        candidate_objective_mode=report.objective_mode,
        baseline=baseline,
        report_id=report.id,
        same_parameter_snapshot=True,
    )