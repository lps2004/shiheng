"""AI decision-point endpoints: critique, explanation, improvement, traces."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from shiheng.ai.contracts import AIRun, CritiqueResult, ExplanationResult, ImprovementResult
from shiheng.ai.service import PlanInsightService
from shiheng.api.deps import get_insights

router = APIRouter(prefix="/api/v1", tags=["ai"])


class ImproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time_limit_s: float | None = Field(default=None, ge=0.5, le=8.0)


@router.post("/plans/{plan_id}/critique", response_model=CritiqueResult)
def critique_plan(
    plan_id: str,
    insights: Annotated[PlanInsightService, Depends(get_insights)],
) -> CritiqueResult:
    return insights.critique(plan_id)


@router.post("/plans/{plan_id}/explanation", response_model=ExplanationResult)
def explain_plan(
    plan_id: str,
    insights: Annotated[PlanInsightService, Depends(get_insights)],
) -> ExplanationResult:
    return insights.explain(plan_id)


@router.post("/plans/{plan_id}/improve", response_model=ImprovementResult)
def improve_plan(
    plan_id: str,
    insights: Annotated[PlanInsightService, Depends(get_insights)],
    payload: ImproveRequest | None = None,
) -> ImprovementResult:
    time_limit_s = payload.time_limit_s if payload and payload.time_limit_s else 5.0
    return insights.improve(plan_id, time_limit_s=time_limit_s)


@router.get("/plans/{plan_id}/ai-runs", response_model=list[AIRun])
def list_ai_runs(
    plan_id: str,
    insights: Annotated[PlanInsightService, Depends(get_insights)],
) -> list[AIRun]:
    return insights.list_runs(plan_id)