"""Plan generation, retrieval, history and replanning endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from shiheng.api.deps import get_export, get_service
from shiheng.api.pdf_response import export_response
from shiheng.api.schemas import (
    GeneratePlanRequest,
    PlanEnvelope,
    PlanSummary,
    ReplanRequest,
    summarize_plan,
)
from shiheng.application.export_contracts import PDF_MEDIA_TYPE
from shiheng.application.plan_export import PlanExportService
from shiheng.application.planning_service import PlanningService

router = APIRouter(prefix="/api/v1", tags=["plans"])


@router.post(
    "/plans",
    response_model=PlanEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_plan(
    payload: GeneratePlanRequest,
    service: Annotated[PlanningService, Depends(get_service)],
) -> PlanEnvelope:
    plan = service.generate(payload.household_id, time_limit_s=payload.time_limit_s)
    return PlanEnvelope(plan=plan)


@router.get("/plans/{plan_id}", response_model=PlanEnvelope)
def get_plan(
    plan_id: str,
    service: Annotated[PlanningService, Depends(get_service)],
) -> PlanEnvelope:
    return PlanEnvelope(plan=service.get(plan_id))


@router.get(
    "/plans/{plan_id}/export.pdf",
    response_class=Response,
    responses={
        200: {
            "content": {PDF_MEDIA_TYPE: {}},
            "description": "A4 printable plan PDF (owner view)",
        }
    },
)
def export_plan_pdf(
    plan_id: str,
    export: Annotated[PlanExportService, Depends(get_export)],
) -> Response:
    return export_response(export.export_plan(plan_id), public=False)


@router.get("/households/{household_id}/plans", response_model=list[PlanSummary])
def list_household_plans(
    household_id: str,
    service: Annotated[PlanningService, Depends(get_service)],
) -> list[PlanSummary]:
    return [summarize_plan(plan) for plan in service.list_by_household(household_id)]


@router.post(
    "/plans/{plan_id}/replan",
    response_model=PlanEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def replan(
    plan_id: str,
    payload: ReplanRequest,
    service: Annotated[PlanningService, Depends(get_service)],
) -> PlanEnvelope:
    plan = service.replan(
        plan_id,
        budget_cny=payload.budget_cny,
        add_allergies={
            member_id: frozenset(allergies)
            for member_id, allergies in payload.add_allergies.items()
        },
        inventory=payload.inventory,
        freeze_days=tuple(payload.freeze_days),
        time_limit_s=payload.time_limit_s,
    )
    return PlanEnvelope(plan=plan)