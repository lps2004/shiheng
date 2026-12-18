"""P1 vision-inventory contracts (FR-H-06).

The model only proposes an ``InventoryDraft``. It cannot write inventory
directly: every draft starts in ``awaiting_confirmation`` and only an explicit
confirm request creates lots. Items below the confidence threshold must carry
an explicit acknowledgement before they can be confirmed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VISION_SCHEMA_VERSION = "p1-vision-v1"
VISION_PROMPT_VERSION = "vision-inventory-v1"
DEFAULT_CONFIDENCE_THRESHOLD = 0.75
MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_MIME = ("image/jpeg", "image/png", "image/webp")
ImageMime = Literal["image/jpeg", "image/png", "image/webp"]
DraftStatus = Literal["awaiting_confirmation", "confirmed", "discarded"]


class InventoryPhotoUpload(BaseModel):
    """Client upload contract: base64 image plus a declared MIME type."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=200)
    mime_type: ImageMime
    image_base64: str = Field(min_length=1, max_length=8_000_000)


class VisionItem(BaseModel):
    """One food item proposed by the vision model (JSON schema boundary)."""

    model_config = ConfigDict(extra="forbid")

    food_id: str = Field(min_length=1, max_length=64)
    grams: float = Field(gt=0, le=5000)
    confidence: float = Field(ge=0.0, le=1.0)


class VisionExtraction(BaseModel):
    """Strict JSON contract returned by a vision client."""

    model_config = ConfigDict(extra="forbid")

    items: list[VisionItem] = Field(default_factory=list, max_length=20)


class InventoryDraftItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    food_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    grams: float = Field(gt=0, le=5000)
    confidence: float = Field(ge=0.0, le=1.0)
    requires_confirmation: bool


class InventoryPhotoDraft(BaseModel):
    """Persisted pending/confirmed/discarded photo recognition result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    household_id: str = Field(min_length=1)
    schema_version: str = VISION_SCHEMA_VERSION
    status: DraftStatus = "awaiting_confirmation"
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt_version: str = VISION_PROMPT_VERSION
    confidence_threshold: float = Field(ge=0.0, le=1.0)
    latency_ms: int = Field(ge=0)
    image_sha256: str = Field(min_length=64, max_length=64)
    image_mime: ImageMime
    image_bytes: int = Field(gt=0)
    image_object_key: str | None = Field(default=None, min_length=1, max_length=512)
    items: list[InventoryDraftItem] = Field(default_factory=list, max_length=20)
    unknown_food_ids: list[str] = Field(default_factory=list, max_length=20)
    created_at: datetime
    resolved_at: datetime | None = None


class ConfirmInventoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    food_id: str = Field(min_length=1, max_length=64)
    grams: float = Field(gt=0, le=5000)
    expires_in_days: int = Field(default=7, ge=0, le=365)
    acknowledge_low_confidence: bool = False


class ConfirmInventoryPhotoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ConfirmInventoryItem] = Field(min_length=1, max_length=20)


class InventoryLotRecord(BaseModel):
    """One confirmed inventory lot created from a photo draft."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    household_id: str = Field(min_length=1)
    draft_id: str = Field(min_length=1)
    food_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    grams: float = Field(gt=0, le=5000)
    expires_in_days: int = Field(ge=0, le=365)
    source: Literal["photo"] = "photo"
    created_at: datetime


class InventoryPhotoConfirmResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    draft: InventoryPhotoDraft
    added_lots: list[InventoryLotRecord]