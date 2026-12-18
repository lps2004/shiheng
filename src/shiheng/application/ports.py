"""Application use cases. Depends on domain ports, not on FastAPI or SQLAlchemy."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from shiheng.ai.contracts import AIRun
from shiheng.ai.preference_contracts import FeedbackEvent, PreferenceProfile
from shiheng.ai.retrieval_contracts import GuidelineChunk
from shiheng.ai.tools.contracts import ToolCallRecord
from shiheng.ai.vision_contracts import (
    InventoryLotRecord,
    InventoryPhotoDraft,
)
from shiheng.application.share_contracts import ShareLink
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


class PreferenceRepository(Protocol):
    """Persistence port for explicit feedback events and derived profiles."""

    def append_feedback(self, event: FeedbackEvent, profile: PreferenceProfile) -> None: ...

    def list_events(self, household_id: str) -> list[FeedbackEvent]: ...

    def delete_feedback(
        self,
        household_id: str,
        event_id: str,
        profile: PreferenceProfile,
    ) -> bool: ...

    def clear_household(self, household_id: str) -> None: ...

    def get_profile(self, household_id: str) -> PreferenceProfile | None: ...


class PreferenceProfileProvider(Protocol):
    """Read-only port consumed by planning to apply soft preference weights."""

    def profile_for_household(self, household_id: str) -> PreferenceProfile: ...


class ShareLinkRepository(Protocol):
    """Persistence port for revocable read-only plan share links."""

    def add(self, link: ShareLink) -> None: ...

    def list_by_plan(self, plan_id: str) -> list[ShareLink]: ...

    def get_by_token_hash(self, token_hash: str) -> ShareLink | None: ...

    def revoke(
        self, share_id: str, household_id: str, revoked_at: datetime
    ) -> ShareLink | None: ...


class ToolAuditRepository(Protocol):
    """Append-only persistence port for MCP tool invocation audit rows."""

    def add(self, record: ToolCallRecord) -> None: ...

    def list_recent(self, *, limit: int = 50) -> list[ToolCallRecord]: ...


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


class ObjectStorage(Protocol):
    """Raw object storage port for uploaded photos and generated artifacts."""

    def put(self, key: str, data: bytes, *, content_type: str) -> None: ...

    def get(self, key: str) -> bytes | None: ...

    def delete(self, key: str) -> None: ...


class InventoryPhotoRepository(Protocol):
    """Persistence port for inventory photo drafts and confirmed photo lots."""

    def add_draft(self, draft: InventoryPhotoDraft) -> None: ...

    def get_draft(self, draft_id: str) -> InventoryPhotoDraft | None: ...

    def list_drafts(self, household_id: str) -> list[InventoryPhotoDraft]: ...

    def discard_draft(self, draft: InventoryPhotoDraft) -> bool: ...

    def confirm_draft(
        self,
        draft: InventoryPhotoDraft,
        lots: list[InventoryLotRecord],
    ) -> bool: ...

    def list_lots(self, household_id: str | None = None) -> list[InventoryLotRecord]: ...