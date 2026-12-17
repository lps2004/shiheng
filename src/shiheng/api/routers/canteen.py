"""Canteen (B) endpoints: generation, PDF, recalculation, release and baseline comparison."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from shiheng.api.deps import ApiState, get_state
from shiheng.api.pdf_response import export_response
from shiheng.application.export_contracts import PDF_MEDIA_TYPE
from shiheng.canteen.adjustments import CanteenRecalculationRequest
from shiheng.canteen.comparison import CanteenBaselineComparison
from shiheng.canteen.models import (
    CanteenReport,
    CanteenReportSummary,
    CanteenTaskView,
)
from shiheng.canteen.release import CanteenPublishRequest

router = APIRouter(prefix="/api/v1", tags=["canteen"])


class CanteenSummary(BaseModel):
    id: str
    name: str
    diner_count: int
    days: int
    meals: list[str]
    budget_per_meal_cny: dict[str, float]
    total_budget_cny: float
    max_dish_per_week: int
    max_cuisine_streak_days: int
    synthetic: bool
    data_version: str


class MealRuleView(BaseModel):
    min_dishes: int
    max_dishes: int
    required_slots: dict[str, int]


class CapacityView(BaseModel):
    meal_type: str
    max_servings: int
    labor_minutes: int
    equipment: list[str]


class CanteenDetail(CanteenSummary):
    meal_rules: dict[str, MealRuleView]
    capacity: list[CapacityView]
    dish_count: int
    standards_count: int


def _summary(state: ApiState) -> CanteenSummary:
    c = state.canteen_catalog.canteen
    return CanteenSummary(
        id=c.id,
        name=c.name,
        diner_count=c.diner_count,
        days=c.days,
        meals=list(c.meals),
        budget_per_meal_cny={k: float(v) for k, v in c.budget_per_meal_cny.items()},
        total_budget_cny=float(c.total_budget_cny),
        max_dish_per_week=c.max_dish_per_week,
        max_cuisine_streak_days=c.max_cuisine_streak_days,
        synthetic=c.synthetic,
        data_version=c.data_version,
    )


@router.get("/canteens", response_model=list[CanteenSummary])
def list_canteens(
    state: Annotated[ApiState, Depends(get_state)],
) -> list[CanteenSummary]:
    return [_summary(state)]


@router.get("/canteens/{canteen_id}", response_model=CanteenDetail)
def get_canteen(
    canteen_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenDetail:
    state.canteen_service.ensure_canteen(canteen_id)
    catalog = state.canteen_catalog
    c = catalog.canteen
    base = _summary(state).model_dump()
    return CanteenDetail(
        **base,
        meal_rules={
            meal: MealRuleView(
                min_dishes=rule.min_dishes,
                max_dishes=rule.max_dishes,
                required_slots={slot: count for slot, count in rule.required_slots.items()},
            )
            for meal, rule in c.meal_rules.items()
        },
        capacity=[
            CapacityView(
                meal_type=cap.meal_type,
                max_servings=cap.max_servings,
                labor_minutes=cap.labor_minutes,
                equipment=list(cap.equipment),
            )
            for cap in catalog.capacities.values()
        ],
        dish_count=len(catalog.dishes),
        standards_count=len(catalog.standards),
    )


@router.post(
    "/canteens/{canteen_id}/reports",
    response_model=CanteenTaskView,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_canteen_report(
    canteen_id: str,
    state: Annotated[ApiState, Depends(get_state)],
    objective: Literal["feasible", "cost"] = "feasible",
) -> CanteenTaskView:
    return state.canteen_tasks.start(canteen_id, minimize_cost=objective == "cost")


@router.get(
    "/canteens/{canteen_id}/reports",
    response_model=list[CanteenReportSummary],
)
def list_canteen_reports(
    canteen_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> list[CanteenReportSummary]:
    return state.canteen_service.list_reports(canteen_id)


@router.get("/canteen-reports/{report_id}", response_model=CanteenReport)
def get_canteen_report(
    report_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenReport:
    return state.canteen_service.get(report_id)


@router.get(
    "/canteen-reports/{report_id}/baseline-comparison",
    response_model=CanteenBaselineComparison,
)
def compare_canteen_report_with_baseline(
    report_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenBaselineComparison:
    """Read-only FR-C-14/FR-E-12 comparison of a report against the rule baseline."""
    return state.canteen_service.compare_with_baseline(report_id)


@router.post(
    "/canteen-reports/{report_id}/recalculate",
    response_model=CanteenTaskView,
    status_code=status.HTTP_202_ACCEPTED,
)
def recalculate_canteen_report(
    report_id: str,
    request: CanteenRecalculationRequest,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenTaskView:
    return state.canteen_tasks.start_recalculation(report_id, request)


@router.post(
    "/canteen-reports/{report_id}/publish",
    response_model=CanteenReport,
)
def publish_canteen_report(
    report_id: str,
    state: Annotated[ApiState, Depends(get_state)],
    request: CanteenPublishRequest | None = None,
) -> CanteenReport:
    return state.canteen_service.publish(report_id, request)


@router.post(
    "/canteen-reports/{report_id}/clone",
    response_model=CanteenReport,
    status_code=status.HTTP_201_CREATED,
)
def clone_canteen_report(
    report_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenReport:
    return state.canteen_service.clone_report(report_id)


@router.get(
    "/canteen-reports/{report_id}/export.pdf",
    response_class=Response,
    responses={
        200: {
            "content": {PDF_MEDIA_TYPE: {}},
            "description": "A4 printable canteen report PDF (menu/cost/nutrition)",
        }
    },
)
def export_canteen_report_pdf(
    report_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> Response:
    return export_response(state.canteen_export.export_report(report_id), public=False)


@router.get("/canteen-tasks/{task_id}", response_model=CanteenTaskView)
def get_canteen_task(
    task_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenTaskView:
    return state.canteen_tasks.get(task_id)


@router.post("/canteen-tasks/{task_id}/cancel", response_model=CanteenTaskView)
def cancel_canteen_task(
    task_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenTaskView:
    return state.canteen_tasks.cancel(task_id)


@router.post(
    "/canteen-tasks/{task_id}/retry",
    response_model=CanteenTaskView,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_canteen_task(
    task_id: str,
    state: Annotated[ApiState, Depends(get_state)],
) -> CanteenTaskView:
    return state.canteen_tasks.retry(task_id)