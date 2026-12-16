"""Application use cases. Depends on domain ports, not on FastAPI or SQLAlchemy."""

from __future__ import annotations

from typing import Protocol

from shiheng.ai.contracts import AIRun
from shiheng.ai.retrieval_contracts import GuidelineChunk
from shiheng.catalog.models import Household
from shiheng.planning.models import Plan


class PlanRepository(Protocol):
    """Persistence port for generated plans."""

    def add(self, plan: Plan) -> None: ...

    def get(self, plan_id: str) -> Plan | None: ...

    def list_by_household(self, household_id: str) -> list[Plan]: ...


class AIRunRepository(Protocol):
    """Persistence port for LLM/fallback observability records."""

    def add(self, run: AIRun) -> None: ...

    def list_by_plan(self, plan_id: str) -> list[AIRun]: ...


class HouseholdRepository(Protocol):
    """Persistence port for households derived from natural-language drafts."""

    def add(self, household: Household, *, base_household_id: str) -> None: ...

    def list_all(self) -> list[Household]: ...


class GuidelineRepository(Protocol):
    """Persistence + vector search port for guideline knowledge cards."""

    def replace_all(
        self,
        chunks: list[GuidelineChunk],
        embeddings: list[list[float]],
        model: str,
    ) -> None: ...

    def list_chunks(self) -> list[GuidelineChunk]: ...

    def embedding_models(self) -> set[str]: ...

    def vector_search(
        self,
        query_embedding: list[float],
        model: str,
        limit: int,
    ) -> list[tuple[str, float]]: ...