"""Guideline RAG endpoint: cited answers or explicit refusal."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from shiheng.ai.rag import RagService
from shiheng.ai.retrieval_contracts import RagAnswer, RagAskRequest
from shiheng.api.deps import get_rag

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


@router.post("/ask", response_model=RagAnswer)
def ask(
    payload: RagAskRequest,
    rag: Annotated[RagService, Depends(get_rag)],
) -> RagAnswer:
    return rag.ask(payload.question)