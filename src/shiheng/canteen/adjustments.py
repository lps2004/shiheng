"""Adjustment contracts and pure parameter application for FR-C-12 recalculation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    NUTRIENTS,
    AppliedAdjustment,
    CanteenParameterSnapshot,
    CanteenReport,
    CanteenStandard,
    DishSwap,
    MealType,
)
from shiheng.shared.errors import ValidationError

_MEAL_LABELS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
_MAX_TOTAL_BUDGET_CNY = Decimal("1000000000")
_MAX_MEAL_BUDGET_CNY = Decimal("1000000")


def _meal_label(meal: str) -> str:
    return _MEAL_LABELS.get(meal, meal)


class BudgetOverride(BaseModel):
    """Override the total budget and/or per-meal per-diner budget (CNY)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_budget_cny: Decimal | None = Field(default=None, gt=0, le=_MAX_TOTAL_BUDGET_CNY)
    budget_per_meal_cny: dict[MealType, Decimal] = Field(default_factory=dict)

    @field_validator("total_budget_cny")
    @classmethod
    def _check_total(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and not value.is_finite():
            raise ValueError("total_budget_cny must be finite")
        return value

    @field_validator("budget_per_meal_cny")
    @classmethod
    def _check_meal_budgets(cls, value: dict[MealType, Decimal]) -> dict[MealType, Decimal]:
        for meal, amount in value.items():
            if not amount.is_finite() or amount <= 0 or amount > _MAX_MEAL_BUDGET_CNY:
                raise ValueError(
                    f"budget for {meal} must be finite, > 0 and <= {_MAX_MEAL_BUDGET_CNY} CNY"
                )
        return value

    @model_validator(mode="after")
    def _require_change(self) -> BudgetOverride:
        if self.total_budget_cny is None and not self.budget_per_meal_cny:
            raise ValueError("budget override requires total_budget_cny or budget_per_meal_cny")
        return self


class StandardOverride(BaseModel):
    """Replace the nutrition window for one meal/nutrient pair."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    meal_type: MealType
    nutrient: str = Field(min_length=1, max_length=64)
    min_value: float | None = None
    max_value: float | None = None

    @field_validator("min_value", "max_value")
    @classmethod
    def _check_finite(cls, value: float | None) -> float | None:
        if value is not None and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("standard bounds must be finite")
        return value

    @model_validator(mode="after")
    def _check_window(self) -> StandardOverride:
        if self.nutrient not in NUTRIENTS:
            raise ValueError(f"unknown nutrient: {self.nutrient}")
        if self.min_value is None and self.max_value is None:
            raise ValueError("standard override requires min_value or max_value")
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value >= self.max_value
        ):
            raise ValueError("min_value must be < max_value")
        return self


class CapacityOverride(BaseModel):
    """Update one meal's kitchen capacity fields (unspecified fields stay)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    meal_type: MealType
    max_servings_per_hour: int | None = Field(default=None, gt=0, le=1_000_000)
    available_hours: float | None = Field(default=None, gt=0, le=24)
    labor_count: int | None = Field(default=None, gt=0, le=100_000)

    @field_validator("available_hours")
    @classmethod
    def _check_hours(cls, value: float | None) -> float | None:
        if value is not None and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("available_hours must be finite")
        return value

    @model_validator(mode="after")
    def _require_change(self) -> CapacityOverride:
        if (
            self.max_servings_per_hour is None
            and self.available_hours is None
            and self.labor_count is None
        ):
            raise ValueError(
                "capacity override requires max_servings_per_hour, available_hours or labor_count"
            )
        return self


class CanteenRecalculationRequest(BaseModel):
    """Request body for POST /api/v1/canteen-reports/{report_id}/recalculate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    budget: BudgetOverride | None = None
    standards: list[StandardOverride] = Field(default_factory=list, max_length=50)
    capacities: list[CapacityOverride] = Field(default_factory=list, max_length=20)
    dish_swaps: list[DishSwap] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _check_request(self) -> CanteenRecalculationRequest:
        if (
            self.budget is None
            and not self.standards
            and not self.capacities
            and not self.dish_swaps
        ):
            raise ValueError("recalculation requires at least one adjustment")
        standard_keys = [(item.meal_type, item.nutrient) for item in self.standards]
        if len(standard_keys) != len(set(standard_keys)):
            raise ValueError("duplicate standards override for the same meal and nutrient")
        capacity_meals = [item.meal_type for item in self.capacities]
        if len(capacity_meals) != len(set(capacity_meals)):
            raise ValueError("duplicate capacities override for the same meal")
        swap_slots = [(item.day, item.meal) for item in self.dish_swaps]
        if len(swap_slots) != len(set(swap_slots)):
            raise ValueError("duplicate dish_swaps for the same day and meal")
        for item in self.dish_swaps:
            if item.from_dish_id == item.to_dish_id:
                raise ValueError("dish swap from_dish_id and to_dish_id must differ")
        return self


@dataclass(frozen=True)
class PreparedAdjustment:
    """A validated adjustment resolved against one parent report/catalog."""

    catalog: CanteenCatalog
    parameters: CanteenParameterSnapshot
    adjustments: tuple[AppliedAdjustment, ...]
    dish_swaps: tuple[DishSwap, ...]


def snapshot_from_catalog(catalog: CanteenCatalog) -> CanteenParameterSnapshot:
    """Capture the adjustable parameter state of a canteen catalog."""
    canteen = catalog.canteen
    return CanteenParameterSnapshot(
        total_budget_cny=canteen.total_budget_cny,
        budget_per_meal_cny={meal: canteen.budget_per_meal_cny[meal] for meal in canteen.meals},
        standards=tuple(catalog.standards),
        capacities=tuple(catalog.capacities[meal] for meal in canteen.meals),
    )


def _fmt_bound(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:g}"


def _base_snapshot(base_report: CanteenReport, catalog: CanteenCatalog) -> CanteenParameterSnapshot:
    snapshot = base_report.parameters
    if snapshot is None:
        return snapshot_from_catalog(catalog)
    missing_meals = [meal for meal in catalog.canteen.meals if meal not in snapshot.budget_per_meal_cny]
    if missing_meals:
        raise ValidationError(
            f"base report parameters missing meal budgets: {', '.join(missing_meals)}"
        )
    return snapshot


def _validate_standard_catalog(
    standards: list[CanteenStandard],
    meal_type: str,
    nutrient: str,
) -> int:
    matches = [
        index
        for index, item in enumerate(standards)
        if item.meal_type == meal_type and item.nutrient == nutrient
    ]
    if len(matches) != 1:
        detail = "unknown" if not matches else "ambiguous"
        raise ValidationError(
            f"{detail} nutrition standard for {meal_type}/{nutrient}",
            details={"meal_type": meal_type, "nutrient": nutrient},
        )
    return matches[0]


def _apply_dish_swaps(
    catalog: CanteenCatalog,
    base_report: CanteenReport,
    dish_swaps: list[DishSwap],
) -> list[AppliedAdjustment]:
    applied: list[AppliedAdjustment] = []
    if not dish_swaps:
        return applied
    facts = catalog.facts()
    menu_by_day = {day.day: day for day in base_report.menu}
    for swap in dish_swaps:
        if swap.day > catalog.canteen.days:
            raise ValidationError(
                f"dish swap day {swap.day} exceeds canteen cycle days {catalog.canteen.days}"
            )
        day_view = menu_by_day.get(swap.day)
        meal_view = (
            next((meal for meal in day_view.meals if meal.meal == swap.meal), None)
            if day_view is not None
            else None
        )
        scheduled = [entry.dish_id for entry in meal_view.dishes] if meal_view is not None else []
        if swap.from_dish_id not in scheduled:
            raise ValidationError(
                f"dish {swap.from_dish_id} is not scheduled on day {swap.day} {swap.meal} "
                "in the base report",
                details={"day": swap.day, "meal": swap.meal, "from_dish_id": swap.from_dish_id},
            )
        if swap.to_dish_id in scheduled:
            raise ValidationError(
                f"dish {swap.to_dish_id} is already scheduled on day {swap.day} {swap.meal} "
                "in the base report",
                details={"day": swap.day, "meal": swap.meal, "to_dish_id": swap.to_dish_id},
            )
        from_fact = facts.get(swap.from_dish_id)
        to_fact = facts.get(swap.to_dish_id)
        if from_fact is None:
            raise ValidationError(f"unknown dish: {swap.from_dish_id}")
        if to_fact is None:
            raise ValidationError(f"unknown dish: {swap.to_dish_id}")
        if swap.meal not in to_fact.dish.meal_types:
            raise ValidationError(
                f"dish {swap.to_dish_id} is not allowed for meal {swap.meal}"
            )
        if to_fact.slot != from_fact.slot:
            raise ValidationError(
                "dish swap must keep the same slot "
                f"({swap.from_dish_id}={from_fact.slot}, {swap.to_dish_id}={to_fact.slot})"
            )
        available_equipment = set(catalog.capacity(swap.meal).equipment)
        missing_equipment = sorted(set(to_fact.equipment) - available_equipment)
        if missing_equipment:
            raise ValidationError(
                f"dish {swap.to_dish_id} requires unavailable equipment for {swap.meal}: "
                f"{', '.join(missing_equipment)}"
            )
        applied.append(
            AppliedAdjustment(
                kind="dish_swap",
                target=f"dish:{swap.day}:{swap.meal}",
                before={"from_dish_id": swap.from_dish_id, "slot": from_fact.slot},
                after={"to_dish_id": swap.to_dish_id, "slot": to_fact.slot},
                summary=(
                    f"换菜：第 {swap.day} 天 {_meal_label(swap.meal)} "
                    f"{from_fact.name}（{swap.from_dish_id}）→ "
                    f"{to_fact.name}（{swap.to_dish_id}）"
                ),
            )
        )
    return applied


def apply_recalculation(
    catalog: CanteenCatalog,
    base_report: CanteenReport,
    request: CanteenRecalculationRequest,
    *,
    next_version: int,
) -> PreparedAdjustment:
    """Validate a request against a base report and build the adjusted problem."""
    if base_report.status != "ok" or base_report.summary is None or not base_report.consistent:
        raise ValidationError(
            "only consistent ok canteen reports can be recalculated",
            details={"report_id": base_report.id, "status": base_report.status},
        )
    if base_report.canteen_id != catalog.canteen.id:
        raise ValidationError(
            f"report belongs to canteen {base_report.canteen_id}, not {catalog.canteen.id}"
        )
    if base_report.data_version != catalog.canteen.data_version:
        raise ValidationError(
            "base report data_version does not match the current canteen catalog",
            details={
                "report_data_version": base_report.data_version,
                "catalog_data_version": catalog.canteen.data_version,
            },
        )

    base_snapshot = _base_snapshot(base_report, catalog)
    total_budget = base_snapshot.total_budget_cny
    meal_budgets = dict(base_snapshot.budget_per_meal_cny)
    standards = list(base_snapshot.standards)
    capacities = {item.meal_type: item for item in base_snapshot.capacities}
    for meal in catalog.canteen.meals:
        if meal not in capacities:
            raise ValidationError(f"base report parameters missing capacity for meal: {meal}")
    applied: list[AppliedAdjustment] = []

    if request.budget is not None:
        if request.budget.total_budget_cny is not None:
            old_total = total_budget
            total_budget = request.budget.total_budget_cny
            applied.append(
                AppliedAdjustment(
                    kind="budget",
                    target="total_budget",
                    before={"total_budget_cny": f"{old_total:.2f}"},
                    after={"total_budget_cny": f"{total_budget:.2f}"},
                    summary=f"总预算 ¥{old_total:.2f} → ¥{total_budget:.2f}",
                )
            )
        for meal in catalog.canteen.meals:
            if meal not in request.budget.budget_per_meal_cny:
                continue
            old_meal_budget = meal_budgets[meal]
            new_meal_budget = request.budget.budget_per_meal_cny[meal]
            meal_budgets[meal] = new_meal_budget
            applied.append(
                AppliedAdjustment(
                    kind="budget",
                    target=f"budget_per_meal:{meal}",
                    before={"budget_per_meal_cny": f"{old_meal_budget:.2f}"},
                    after={"budget_per_meal_cny": f"{new_meal_budget:.2f}"},
                    summary=(
                        f"{_meal_label(meal)}每餐预算（每人） "
                        f"¥{old_meal_budget:.2f} → ¥{new_meal_budget:.2f}"
                    ),
                )
            )

    for standard_override in request.standards:
        index = _validate_standard_catalog(
            standards,
            standard_override.meal_type,
            standard_override.nutrient,
        )
        old_standard = standards[index]
        new_standard = old_standard.model_copy(
            update={
                "min_value": standard_override.min_value,
                "max_value": standard_override.max_value,
                "version": f"{old_standard.version}+recalc-v{next_version}",
            }
        )
        standards[index] = new_standard
        applied.append(
            AppliedAdjustment(
                kind="standard",
                target=(
                    f"standard:{standard_override.meal_type}:"
                    f"{standard_override.nutrient}"
                ),
                before={
                    "min_value": old_standard.min_value,
                    "max_value": old_standard.max_value,
                },
                after={
                    "min_value": standard_override.min_value,
                    "max_value": standard_override.max_value,
                },
                summary=(
                    f"营养标准：{_meal_label(standard_override.meal_type)} "
                    f"{standard_override.nutrient} "
                    f"[{_fmt_bound(old_standard.min_value)}, {_fmt_bound(old_standard.max_value)}] → "
                    f"[{_fmt_bound(standard_override.min_value)}, "
                    f"{_fmt_bound(standard_override.max_value)}]"
                ),
            )
        )

    for capacity_override in request.capacities:
        meal = capacity_override.meal_type
        if meal not in capacities:
            raise ValidationError(f"unknown capacity meal: {meal}")
        old_capacity = capacities[meal]
        updates: dict[str, Any] = {}
        before: dict[str, Any] = {}
        after: dict[str, Any] = {}
        parts: list[str] = []
        if capacity_override.max_servings_per_hour is not None:
            updates["max_servings_per_hour"] = capacity_override.max_servings_per_hour
            before["max_servings_per_hour"] = old_capacity.max_servings_per_hour
            after["max_servings_per_hour"] = capacity_override.max_servings_per_hour
            parts.append(
                f"每小时份数 {old_capacity.max_servings_per_hour} → "
                f"{capacity_override.max_servings_per_hour}"
            )
        if capacity_override.available_hours is not None:
            updates["available_hours"] = capacity_override.available_hours
            before["available_hours"] = old_capacity.available_hours
            after["available_hours"] = capacity_override.available_hours
            parts.append(
                f"可用工时 {old_capacity.available_hours:g} → "
                f"{capacity_override.available_hours:g} 小时"
            )
        if capacity_override.labor_count is not None:
            updates["labor_count"] = capacity_override.labor_count
            before["labor_count"] = old_capacity.labor_count
            after["labor_count"] = capacity_override.labor_count
            parts.append(
                f"用工人数 {old_capacity.labor_count} → {capacity_override.labor_count}"
            )
        capacities[meal] = old_capacity.model_copy(update=updates)
        applied.append(
            AppliedAdjustment(
                kind="capacity",
                target=f"capacity:{meal}",
                before=before,
                after=after,
                summary=f"产能：{_meal_label(meal)} " + "；".join(parts),
            )
        )

    if request.dish_swaps:
        applied.extend(_apply_dish_swaps(catalog, base_report, list(request.dish_swaps)))

    new_canteen = catalog.canteen.model_copy(
        update={
            "total_budget_cny": total_budget,
            "budget_per_meal_cny": {meal: meal_budgets[meal] for meal in catalog.canteen.meals},
        }
    )
    adjusted_catalog = replace(
        catalog,
        canteen=new_canteen,
        standards=tuple(standards),
        capacities={meal: capacities[meal] for meal in catalog.canteen.meals},
    )
    parameters = CanteenParameterSnapshot(
        total_budget_cny=total_budget,
        budget_per_meal_cny={meal: meal_budgets[meal] for meal in catalog.canteen.meals},
        standards=tuple(standards),
        capacities=tuple(capacities[meal] for meal in catalog.canteen.meals),
    )
    return PreparedAdjustment(
        catalog=adjusted_catalog,
        parameters=parameters,
        adjustments=tuple(applied),
        dish_swaps=tuple(request.dish_swaps),
    )