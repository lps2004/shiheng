"""Natural-language intake endpoints: understand, clarify, commit."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from shiheng.ai.intake import IntakeService
from shiheng.ai.intake_contracts import (
    ClarifyRequest,
    CommitRequest,
    CommitResult,
    IntakeResult,
    UnderstandRequest,
)
from shiheng.api.deps import get_intake

router = APIRouter(prefix="/api/v1/intake", tags=["intake"])


@router.post("/understand", response_model=IntakeResult)
def understand(
    payload: UnderstandRequest,
    intake: Annotated[IntakeService, Depends(get_intake)],
) -> IntakeResult:
    return intake.understand(payload.household_id, payload.text)


@router.post("/clarify", response_model=IntakeResult)
def clarify(
    payload: ClarifyRequest,
    intake: Annotated[IntakeService, Depends(get_intake)],
) -> IntakeResult:
    return intake.clarify(
        payload.household_id,
        payload.draft,
        payload.questions,
        payload.answers,
        payload.round,
        guardrail_flags=payload.guardrail_flags,
        meta=payload.meta,
    )


@router.post("/commit", response_model=CommitResult)
def commit(
    payload: CommitRequest,
    intake: Annotated[IntakeService, Depends(get_intake)],
) -> CommitResult:
    base_id = payload.draft.household_id
    derived = intake.commit(payload.draft)
    return CommitResult(
        household_id=derived.id,
        base_household_id=base_id,
        name=derived.name,
        members=len(derived.members),
        weekly_budget_cny=float(derived.weekly_budget_cny),
        equipment=sorted(derived.equipment),
        max_cook_minutes=derived.max_cook_minutes,
        allergies={
            member.id: sorted(member.allergies)
            for member in derived.members
            if member.allergies
        },
    )