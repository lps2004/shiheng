"""Canteen (B) domain models: 28-day cyclic menu, standards, capacity, procurement."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from shiheng.catalog.models import Nutrients
from shiheng.planning.models import MEALS, MealType, SlotType

__all__ = [
    "MEALS",
    "MealType",
    "SlotType",
]
from shiheng.shared.units import to_cents

NUTRIENTS: tuple[str, ...] = (
    "energy_kcal",
    "protein_g",
    "fat_g",
    "carbs_g",
    "fiber_g",
    "sodium_mg",
    "calcium_mg",
    "iron_mg",
    "vitamin_c_mg",
)


class MealRule(BaseModel):
    """How many dishes and which slots a meal must contain."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    min_dishes: int = Field(ge=1)
    max_dishes: int = Field(ge=1)
    required_slots: dict[SlotType, int] = Field(default_factory=dict)


class Canteen(BaseModel):
    """One canteen scenario. ``budget_per_meal_cny`` is per diner per meal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    diner_count: int = Field(gt=0, le=100_000)
    region: str = "CN"
    currency: str = "CNY"
    days: int = Field(default=28, ge=1, le=28)
    meals: tuple[MealType, ...] = MEALS
    budget_per_meal_cny: dict[MealType, Decimal]
    total_budget_cny: Decimal = Field(gt=0)
    max_dish_per_week: int = Field(default=2, ge=1)
    max_cuisine_streak_days: int = Field(default=3, ge=1)
    max_lead_time_days: int = Field(default=3, ge=0)
    meal_rules: dict[MealType, MealRule]
    synthetic: bool = True
    data_version: str = "v0.1"

    def meal_budget_cents(self, meal: MealType) -> int:
        """Per-meal total budget in cents (per-person budget x diner count)."""
        return to_cents(self.budget_per_meal_cny[meal]) * self.diner_count

    @property
    def total_budget_cents(self) -> int:
        return to_cents(self.total_budget_cny)

    def rule(self, meal: MealType) -> MealRule:
        return self.meal_rules[meal]


class RegionPricePolicy(BaseModel):
    """Synthetic regional price multiplier for a canteen profile.

    ``price_index`` scales the shared fixture food prices so multi-region
    scenarios can be evaluated deterministically. It is an explicit synthetic
    fixture, not observed regional market pricing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    region: str = Field(min_length=1)
    label: str = Field(min_length=1)
    price_index: Decimal = Field(gt=0, le=10)
    synthetic: bool = True
    data_version: str = "v0.1"


class Dish(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    recipe_id: str = Field(min_length=1)
    meal_types: tuple[MealType, ...]
    batch_yield_servings: int = Field(gt=0)
    synthetic: bool = True


class CanteenStandard(BaseModel):
    """One hard per-diner nutrient window for one meal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    meal_type: MealType
    nutrient: str = Field(min_length=1)
    min_value: float | None = None
    max_value: float | None = None
    unit: str = Field(min_length=1)
    source: str = Field(min_length=1)
    version: str = Field(min_length=1)

    def contains(self, value: float) -> bool:
        above_min = self.min_value is None or value >= self.min_value
        below_max = self.max_value is None or value <= self.max_value
        return above_min and below_max


class CanteenCapacity(BaseModel):
    """Per-meal kitchen capacity: equipment throughput and labor minutes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    meal_type: MealType
    max_servings_per_hour: int = Field(gt=0)
    available_hours: float = Field(gt=0)
    labor_count: int = Field(gt=0)
    equipment: tuple[str, ...] = ()

    @property
    def max_servings(self) -> int:
        return int(self.max_servings_per_hour * self.available_hours)

    @property
    def labor_minutes(self) -> int:
        return int(self.labor_count * self.available_hours * 60)


class CanteenParameterSnapshot(BaseModel):
    """Effective adjustable parameters captured by a persisted report.

    This is the self-contained input state for FR-C-12 recalculation: a new
    report starts from its parent's snapshot (or the fixture catalog for a
    legacy v1 report without a snapshot) and stores the resulting snapshot.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_budget_cny: Decimal = Field(gt=0)
    budget_per_meal_cny: dict[MealType, Decimal]
    standards: tuple[CanteenStandard, ...] = ()
    capacities: tuple[CanteenCapacity, ...] = ()


class ProcurementSupplier(BaseModel):
    """Supplier contract for one food: who delivers and how early to order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str = Field(min_length=1)
    supplier: str = Field(min_length=1)
    lead_time_days: int = Field(ge=0)


class DishFacts(BaseModel):
    """Everything the solver, verifier and report need about one dish."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dish: Dish
    recipe_id: str
    name: str
    slot: SlotType
    cuisine: Literal["chinese", "western"]
    equipment: tuple[str, ...]
    time_minutes: int
    batch_yield_servings: int
    batches_required: int
    nutrition_per_serving: Nutrients
    cost_millicents: int = Field(ge=0)
    allergens: tuple[str, ...] = ()

    @property
    def dish_id(self) -> str:
        return self.dish.id

    @property
    def cost_cents_per_serving(self) -> int:
        return self.cost_millicents // 1000


class CycleMenuEntry(BaseModel):
    """One dish scheduled on one day in one meal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int = Field(ge=1, le=28)
    meal: MealType
    slot: SlotType
    dish_id: str = Field(min_length=1)
    servings: int = Field(gt=0)


class DishSwap(BaseModel):
    """Replace one scheduled dish at a specific day/meal with another dish."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int = Field(ge=1, le=28)
    meal: MealType
    from_dish_id: str = Field(min_length=1)
    to_dish_id: str = Field(min_length=1)


class CycleMenuDraft(BaseModel):
    """Solver output before verification and report construction."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    canteen_id: str = Field(min_length=1)
    start_date: date
    days: int = Field(ge=1, le=28)
    entries: tuple[CycleMenuEntry, ...]
    status: Literal["optimal", "feasible"]
    solve_ms: int = Field(ge=0)
    solver: str = "ortools-cp-sat"
    solver_version: str = "fixture"
    objective_millicents: int = Field(ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConflictDiagnosis(BaseModel):
    """Why a canteen menu could not be produced.

    ``conflict_groups`` are constraint groups whose individual relaxation makes
    the model feasible again (a cheap single-constraint explanation). When no
    single relaxation is enough, ``solver_status`` is ``unknown`` and the list
    may be empty; it must never be disguised as a feasible answer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    solver_status: str
    conflict_groups: tuple[str, ...] = ()
    probes: list[dict[str, Any]] = Field(default_factory=list)
    message: str = ""


class CanteenViolation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    message: str
    day: int | None = None
    meal: MealType | None = None
    detail: dict[str, Any] = Field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "day": self.day,
            "meal": self.meal,
            "detail": self.detail,
        }

class MenuDishView(BaseModel):
    """One dish on one day and meal in the read-only report."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dish_id: str
    name: str
    slot: SlotType
    cuisine: str
    servings: int
    cost_cents_per_serving: int
    allergens: tuple[str, ...] = ()


class MenuMealView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    meal: MealType
    dishes: list[MenuDishView]
    cost_cents_per_serving: int
    nutrition_per_serving: dict[str, float]


class MenuDayView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int
    meals: list[MenuMealView]
    cost_cents: int


class NutritionCheckView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int
    meal: MealType
    nutrient: str
    actual: float
    min_value: float | None = None
    max_value: float | None = None
    unit: str
    passed: bool


class CapacityMealView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int
    meal: MealType
    dishes: int
    servings: int
    max_servings: int
    labor_minutes: int
    labor_capacity_minutes: int


class PackagingView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str
    name: str
    required_g: float
    pack_size_g: float
    packs: int
    purchase_g: float
    waste_g: float
    cost_cents: int


class ConsistencyCheckView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    passed: bool
    detail: str = ""


class AppliedAdjustment(BaseModel):
    """One resolved adjustment applied when creating a derived report version."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["budget", "standard", "capacity", "dish_swap"]
    target: str
    before: dict[str, Any] = Field(default_factory=dict)
    after: dict[str, Any] = Field(default_factory=dict)
    summary: str


class ReportSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    days: int
    diner_count: int
    entries: int
    unique_dishes: int
    total_cost_cents: int
    total_budget_cents: int
    budget_utilization: float
    per_diner_day_cost_cents: int
    nutrition_checks: int
    nutrition_passed: int
    nutrition_pass_rate: float
    capacity_checks: int
    packaging_items: int
    packaging_packs: int
    packaging_cost_cents: int
    waste_g: float
    waste_rate: float


class CanteenReport(BaseModel):
    """Read-only canteen report returned by the API (P0 report-only scope)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    canteen_id: str
    canteen_name: str
    status: Literal["ok", "infeasible", "unknown"]
    created_at: datetime
    report_version: str = "1.0"
    version: int = Field(default=1, ge=1)
    objective_mode: Literal["feasible", "cost"] = "feasible"
    parent_report_id: str | None = None
    published_at: datetime | None = None
    locked: bool = False
    publication_note: str | None = None
    adjustments: list[AppliedAdjustment] = Field(default_factory=list)
    parameters: CanteenParameterSnapshot | None = None
    data_version: str
    synthetic: bool
    solver_status: str
    solve_ms: int
    objective_millicents: int
    summary: ReportSummary | None = None
    menu: list[MenuDayView] = Field(default_factory=list)
    nutrition_checks: list[NutritionCheckView] = Field(default_factory=list)
    capacity: list[CapacityMealView] = Field(default_factory=list)
    packaging: list[PackagingView] = Field(default_factory=list)
    violations: list[CanteenViolation] = Field(default_factory=list)
    consistency_checks: list[ConsistencyCheckView] = Field(default_factory=list)
    consistent: bool = False
    conflict_diagnosis: ConflictDiagnosis | None = None


class CanteenReportSummary(BaseModel):
    """Lightweight list item for report history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    canteen_id: str
    status: Literal["ok", "infeasible", "unknown"]
    created_at: datetime
    version: int = Field(default=1, ge=1)
    parent_report_id: str | None = None
    published_at: datetime | None = None
    locked: bool = False
    publication_note: str | None = None
    total_cost_cents: int | None = None
    total_budget_cents: int | None = None
    budget_utilization: float | None = None
    nutrition_pass_rate: float | None = None


class CanteenTaskView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    canteen_id: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    created_at: datetime
    kind: Literal["generate", "recalculate"] = "generate"
    source_report_id: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    report_id: str | None = None
    error: str | None = None


class PackagingRow(BaseModel):
    """One food's packaging result in the independent verification."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str
    name: str
    required_g: float
    pack_size_g: float
    packs: int
    purchase_g: float
    waste_g: float
    pack_price_cents: int
    cost_cents: int
