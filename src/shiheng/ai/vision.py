"""Vision-based inventory draft service (P1 FR-H-06).

The vision model returns a strict JSON draft; guardrails validate image type,
size and magic bytes before any external call. The draft is persisted as
``awaiting_confirmation`` and never changes household inventory until the user
explicitly confirms it. Low-confidence items require an explicit per-item
acknowledgement in the confirm payload.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.contracts import AIRun
from shiheng.ai.ports import VisionClient
from shiheng.ai.vision_contracts import (
    ALLOWED_IMAGE_MIME,
    DEFAULT_CONFIDENCE_THRESHOLD,
    VISION_PROMPT_VERSION,
    VISION_SCHEMA_VERSION,
    ConfirmInventoryPhotoRequest,
    InventoryDraftItem,
    InventoryLotRecord,
    InventoryPhotoConfirmResponse,
    InventoryPhotoDraft,
    InventoryPhotoUpload,
    VisionExtraction,
)
from shiheng.application.ports import (
    AIRunRepository,
    InventoryPhotoRepository,
    ObjectStorage,
)
from shiheng.catalog.models import InventoryLot
from shiheng.catalog.repository import Catalog
from shiheng.shared.errors import (
    AIOutputInvalidError,
    ConflictError,
    NotFoundError,
    StorageUnavailableError,
    ValidationError,
)

_IMAGE_EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}

VISION_SYSTEM = (
    "你是食衡的库存拍照识别器.只识别图片中可见的食材种类与数量,"
    "不提供健康,医疗,饮食建议,不输出与食材识别无关的内容."
    "只输出一个 JSON 对象,字段为 items,每个元素包含 food_id,grams,confidence."
)

_VISION_USER_TEMPLATE = (
    "请识别这张库存照片中的食材,只能使用下列候选 food_id,不要编造候选表外的 id.\n"
    "数量用克(grams)估算,置信度为 0 到 1 的小数.无法确定时返回空 items.\n"
    "候选食材:\n{foods}\n"
    '只输出 JSON:{{"items":[{{"food_id":"rice","grams":500,"confidence":0.9}}]}}'
)


def build_vision_prompt(catalog: Catalog) -> str:
    foods = "\n".join(
        f"- {food.id}: {food.name} ({food.category})"
        for food in sorted(catalog.foods.values(), key=lambda item: item.id)
    )
    return _VISION_USER_TEMPLATE.format(foods=foods)


def validate_image_upload(
    upload: InventoryPhotoUpload, *, max_bytes: int = 5 * 1024 * 1024
) -> bytes:
    if upload.mime_type not in ALLOWED_IMAGE_MIME:
        raise ValidationError(f"unsupported image mime type: {upload.mime_type}")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    try:
        data = base64.b64decode(upload.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError("image_base64 is not valid base64") from exc
    if not data:
        raise ValidationError("image is empty")
    if len(data) > max_bytes:
        raise ValidationError(f"image exceeds {max_bytes} bytes limit")
    mime = upload.mime_type
    if mime == "image/jpeg" and not data.startswith(b"\xff\xd8\xff"):
        raise ValidationError("file content does not match image/jpeg")
    if mime == "image/png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValidationError("file content does not match image/png")
    if mime == "image/webp" and not (
        len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    ):
        raise ValidationError("file content does not match image/webp")
    return data


def _close_truncated_json_object(candidate: str) -> str | None:
    """Close only missing trailing brackets when the rest of JSON is balanced."""
    stack: list[str] = []
    in_string = False
    escaped = False
    for char in candidate:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            stack.append("}")
        elif char == "[":
            stack.append("]")
        elif char in "}]":
            if not stack or stack[-1] != char:
                return None
            stack.pop()
    if in_string or not stack:
        return None
    return candidate + "".join(reversed(stack))


def _parse_vision_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    start = cleaned.find("{")
    if start == -1:
        raise AIOutputInvalidError("LLM response does not contain a JSON object")
    decoder = json.JSONDecoder()
    try:
        payload, _ = decoder.raw_decode(cleaned, start)
    except json.JSONDecodeError as exc:
        repaired = _close_truncated_json_object(cleaned[start:])
        if repaired is None:
            raise AIOutputInvalidError(f"invalid JSON from LLM: {exc}") from exc
        try:
            payload = json.loads(repaired)
        except json.JSONDecodeError as repaired_exc:
            raise AIOutputInvalidError(
                f"invalid JSON from LLM: {repaired_exc}"
            ) from repaired_exc
        if payload is None:
            raise AIOutputInvalidError(f"invalid JSON from LLM: {exc}") from exc
    if not isinstance(payload, dict):
        raise AIOutputInvalidError("LLM JSON must be an object")
    return payload


def parse_vision_extraction(text: str) -> VisionExtraction:
    payload = _parse_vision_json_object(text)
    try:
        return VisionExtraction.model_validate(payload)
    except PydanticValidationError as exc:
        raise AIOutputInvalidError(f"invalid vision JSON output: {exc}") from exc


def aggregate_vision_extraction(
    extraction: VisionExtraction,
    catalog: Catalog,
    *,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> tuple[list[InventoryDraftItem], list[str]]:
    """Filter unknown catalog ids, merge known foods, and return draft items.

    An individual unknown food id is ignored (recorded for caller visibility)
    instead of rejecting the whole draft; an output whose items are all
    unknown still fails, and an empty extraction remains an empty draft.
    """
    unknown_food_ids = sorted(
        {item.food_id for item in extraction.items if item.food_id not in catalog.foods}
    )
    aggregated: dict[str, tuple[float, float]] = {}
    known_item_count = 0
    for item in extraction.items:
        if item.food_id not in catalog.foods:
            continue
        known_item_count += 1
        previous = aggregated.get(item.food_id)
        if previous is None:
            aggregated[item.food_id] = (item.grams, item.confidence)
        else:
            grams = previous[0] + item.grams
            if grams > 5000:
                raise AIOutputInvalidError(
                    f"vision output grams exceed 5000 for food: {item.food_id}"
                )
            aggregated[item.food_id] = (grams, min(previous[1], item.confidence))
    if extraction.items and known_item_count == 0:
        raise AIOutputInvalidError(
            "vision output contains no known catalog foods: "
            + ", ".join(unknown_food_ids)
        )
    result: list[InventoryDraftItem] = []
    for food_id, (grams, confidence) in sorted(aggregated.items()):
        rounded_confidence = round(confidence, 4)
        result.append(
            InventoryDraftItem(
                food_id=food_id,
                name=catalog.food(food_id).name,
                grams=round(grams, 3),
                confidence=rounded_confidence,
                requires_confirmation=rounded_confidence < confidence_threshold,
            )
        )
    return result, unknown_food_ids


class InventoryPhotoService:
    """Application use cases for photo inventory draft -> explicit confirmation."""

    def __init__(
        self,
        catalog: Catalog,
        repository: InventoryPhotoRepository,
        ai_runs: AIRunRepository,
        vision: VisionClient,
        *,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        max_image_bytes: int = 5 * 1024 * 1024,
        object_storage: ObjectStorage | None = None,
    ) -> None:
        if not 0.0 <= confidence_threshold <= 1.0:
            raise ValueError("confidence_threshold must be between 0 and 1")
        if max_image_bytes <= 0:
            raise ValueError("max_image_bytes must be positive")
        self._catalog = catalog
        self._repository = repository
        self._ai_runs = ai_runs
        self._vision = vision
        self._confidence_threshold = confidence_threshold
        self._max_image_bytes = max_image_bytes
        self._object_storage = object_storage
        self._inventory_loaded = False

    @staticmethod
    def _image_object_key(draft_id: str, mime_type: str) -> str:
        return f"inventory-photos/{draft_id}.{_IMAGE_EXTENSIONS[mime_type]}"

    def _discard_stored_image(self, key: str | None) -> None:
        """Best-effort cleanup for a failed analyze that stored bytes first."""
        if key is None or self._object_storage is None:
            return
        with contextlib.suppress(StorageUnavailableError):
            self._object_storage.delete(key)

    # ------------------------------------------------------------- lifecycle
    def load_persisted_inventory(self) -> None:
        """Apply confirmed photo lots from DB onto in-memory households at startup."""
        if self._inventory_loaded:
            return
        grouped: dict[str, list[InventoryLot]] = {}
        for lot in self._repository.list_lots():
            if lot.household_id not in self._catalog.households:
                continue
            grouped.setdefault(lot.household_id, []).append(
                InventoryLot(
                    food_id=lot.food_id,
                    grams=lot.grams,
                    expires_in_days=lot.expires_in_days,
                    note=f"photo:{lot.draft_id}",
                )
            )
        for household_id, lots in grouped.items():
            self._catalog.add_inventory_lots(household_id, lots)
        self._inventory_loaded = True

    # ---------------------------------------------------------------- public
    def analyze(
        self,
        household_id: str,
        upload: InventoryPhotoUpload,
        *,
        now: datetime | None = None,
    ) -> InventoryPhotoDraft:
        self._catalog.household(household_id)
        image_bytes = validate_image_upload(upload, max_bytes=self._max_image_bytes)
        image_sha256 = hashlib.sha256(image_bytes).hexdigest()
        draft_id = f"vinv-{uuid4().hex[:12]}"
        object_key: str | None = None
        if self._object_storage is not None:
            object_key = self._image_object_key(draft_id, upload.mime_type)
            self._object_storage.put(
                object_key,
                image_bytes,
                content_type=upload.mime_type,
            )
        try:
            response = self._vision.analyze(
                image_bytes=image_bytes,
                mime_type=upload.mime_type,
                system=VISION_SYSTEM,
                user=build_vision_prompt(self._catalog),
            )
            extraction = parse_vision_extraction(response.text)
        except Exception:
            self._discard_stored_image(object_key)
            raise
        items, unknown_food_ids = aggregate_vision_extraction(
            extraction,
            self._catalog,
            confidence_threshold=self._confidence_threshold,
        )
        created_at = now or datetime.now(UTC)
        draft = InventoryPhotoDraft(
            id=draft_id,
            household_id=household_id,
            schema_version=VISION_SCHEMA_VERSION,
            status="awaiting_confirmation",
            provider=response.provider,
            model=response.model,
            prompt_version=VISION_PROMPT_VERSION,
            confidence_threshold=self._confidence_threshold,
            latency_ms=response.latency_ms,
            image_sha256=image_sha256,
            image_mime=upload.mime_type,
            image_bytes=len(image_bytes),
            image_object_key=object_key,
            items=items,
            unknown_food_ids=unknown_food_ids,
            created_at=created_at,
        )
        try:
            self._repository.add_draft(draft)
        except Exception:
            self._discard_stored_image(object_key)
            raise
        self._ai_runs.add(
            AIRun(
                id=f"run-{uuid4().hex[:12]}",
                plan_id=None,
                kind="vision",
                provider=response.provider,
                model=response.model,
                prompt_version=VISION_PROMPT_VERSION,
                latency_ms=response.latency_ms,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                source="llm",
                fallback_reason=None,
                output={
                    "draft_id": draft.id,
                    "image_sha256": draft.image_sha256,
                    "items": [
                        item.model_dump(mode="json") for item in draft.items
                    ],
                    "unknown_food_ids": draft.unknown_food_ids,
                },
                created_at=created_at,
            )
        )
        return draft

    def list_drafts(self, household_id: str) -> list[InventoryPhotoDraft]:
        self._catalog.household(household_id)
        return self._repository.list_drafts(household_id)

    def get_draft(self, household_id: str, draft_id: str) -> InventoryPhotoDraft:
        self._catalog.household(household_id)
        draft = self._repository.get_draft(draft_id)
        if draft is None or draft.household_id != household_id:
            raise NotFoundError(f"unknown inventory photo draft: {draft_id}")
        return draft

    def get_image(self, household_id: str, draft_id: str) -> tuple[bytes, str]:
        """Read the original uploaded image, enforcing household scope and checksum."""
        draft = self.get_draft(household_id, draft_id)
        if draft.image_object_key is None:
            raise NotFoundError(f"inventory photo image is not stored: {draft_id}")
        if self._object_storage is None:
            raise StorageUnavailableError("object storage is not configured")
        data = self._object_storage.get(draft.image_object_key)
        if data is None:
            raise NotFoundError(f"inventory photo image object is missing: {draft_id}")
        if hashlib.sha256(data).hexdigest() != draft.image_sha256:
            raise StorageUnavailableError(
                "stored inventory photo image failed checksum verification"
            )
        return data, draft.image_mime

    def confirm(
        self,
        household_id: str,
        draft_id: str,
        request: ConfirmInventoryPhotoRequest,
        *,
        now: datetime | None = None,
    ) -> InventoryPhotoConfirmResponse:
        self._catalog.household(household_id)
        draft = self.get_draft(household_id, draft_id)
        if draft.status != "awaiting_confirmation":
            raise ConflictError(
                f"inventory photo draft is already {draft.status}: {draft_id}"
            )
        proposed = {item.food_id: item for item in draft.items}
        missing_ack = sorted(
            item.food_id
            for item in request.items
            if item.food_id in proposed
            and proposed[item.food_id].requires_confirmation
            and not item.acknowledge_low_confidence
        )
        if missing_ack:
            raise ValidationError(
                "low-confidence items require explicit confirmation: "
                + ", ".join(missing_ack),
                details={"food_ids": missing_ack},
            )
        resolved_at = now or datetime.now(UTC)
        lots: list[InventoryLotRecord] = []
        for item in request.items:
            food = self._catalog.food(item.food_id)
            lots.append(
                InventoryLotRecord(
                    id=f"lot-{uuid4().hex[:12]}",
                    household_id=household_id,
                    draft_id=draft_id,
                    food_id=food.id,
                    name=food.name,
                    grams=item.grams,
                    expires_in_days=item.expires_in_days,
                    created_at=resolved_at,
                )
            )
        updated = draft.model_copy(
            update={"status": "confirmed", "resolved_at": resolved_at}
        )
        if not self._repository.confirm_draft(updated, lots):
            raise ConflictError(
                f"inventory photo draft was already resolved: {draft_id}"
            )
        self._catalog.add_inventory_lots(
            household_id,
            [
                InventoryLot(
                    food_id=lot.food_id,
                    grams=lot.grams,
                    expires_in_days=lot.expires_in_days,
                    note=f"photo:{lot.draft_id}",
                )
                for lot in lots
            ],
        )
        return InventoryPhotoConfirmResponse(draft=updated, added_lots=lots)

    def discard(
        self,
        household_id: str,
        draft_id: str,
        *,
        now: datetime | None = None,
    ) -> InventoryPhotoDraft:
        self._catalog.household(household_id)
        draft = self.get_draft(household_id, draft_id)
        if draft.status == "discarded":
            return draft
        if draft.status != "awaiting_confirmation":
            raise ConflictError(
                f"confirmed inventory photo draft cannot be discarded: {draft_id}"
            )
        updated = draft.model_copy(
            update={
                "status": "discarded",
                "resolved_at": now or datetime.now(UTC),
            }
        )
        if not self._repository.discard_draft(updated):
            raise ConflictError(
                f"inventory photo draft was already resolved: {draft_id}"
            )
        self._discard_stored_image(draft.image_object_key)
        return updated