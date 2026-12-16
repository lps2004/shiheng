"""Contracts for revocable read-only household plan share links (P1, FR-H-16)."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shiheng.planning.models import MealType, SlotType

SHARE_SCHEMA_VERSION: Literal["p1-share-v1"] = "p1-share-v1"
DEFAULT_SHARE_TTL_DAYS = 7
MAX_SHARE_TTL_DAYS = 90

ShareStatus = Literal["active", "expired", "revoked"]


class ShareLinkCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_in_days: int = Field(default=DEFAULT_SHARE_TTL_DAYS, ge=1, le=MAX_SHARE_TTL_DAYS)


class ShareLink(BaseModel):
    """Internal persisted share-link record. ``token_hash`` is never returned."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    plan_id: str = Field(min_length=1)
    household_id: str = Field(min_length=1)
    token_hash: str = Field(min_length=64, max_length=64)
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


class ShareLinkSummary(BaseModel):
    """Caller-visible share metadata without the token or token hash."""

    model_config = ConfigDict(extra="forbid")

    id: str
    plan_id: str
    status: ShareStatus
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


class ShareLinkCreated(BaseModel):
    """Creation response: the raw token is returned exactly once."""

    model_config = ConfigDict(extra="forbid")

    link: ShareLinkSummary
    token: str
    public_path: str


class SharedPlanItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meal: MealType
    slot: SlotType
    recipe_name: str
    servings: float
    cost_cny: float


class SharedPlanDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: int
    items: list[SharedPlanItem]


class SharedGroceryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    category: str
    purchase_g: float
    pack_count: int
    pack_size_g: float
    cost_cny: float


class SharedPlanView(BaseModel):
    """Public read-only projection: whitelisted plan content, no household/member data."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["p1-share-v1"] = SHARE_SCHEMA_VERSION
    plan_version: int
    currency: str = "CNY"
    total_cost_cny: float
    days: list[SharedPlanDay]
    grocery: list[SharedGroceryItem]
    expires_at: datetime


def hash_share_token(token: str) -> str:
    """Share links are bearer secrets; only this digest is stored."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()