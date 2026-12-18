"""Inventory photo recognition draft and confirmation endpoints (P1 FR-H-06)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response

from shiheng.ai.vision import InventoryPhotoService
from shiheng.ai.vision_contracts import (
    ConfirmInventoryPhotoRequest,
    InventoryPhotoConfirmResponse,
    InventoryPhotoDraft,
    InventoryPhotoUpload,
)
from shiheng.api.deps import get_inventory_photos

router = APIRouter(prefix="/api/v1", tags=["inventory-photos"])


@router.post(
    "/households/{household_id}/inventory-photos/analyze",
    response_model=InventoryPhotoDraft,
    status_code=status.HTTP_201_CREATED,
)
def analyze_inventory_photo(
    household_id: str,
    payload: InventoryPhotoUpload,
    photos: Annotated[InventoryPhotoService, Depends(get_inventory_photos)],
) -> InventoryPhotoDraft:
    return photos.analyze(household_id, payload)


@router.get(
    "/households/{household_id}/inventory-photos",
    response_model=list[InventoryPhotoDraft],
)
def list_inventory_photos(
    household_id: str,
    photos: Annotated[InventoryPhotoService, Depends(get_inventory_photos)],
) -> list[InventoryPhotoDraft]:
    return photos.list_drafts(household_id)


@router.get(
    "/households/{household_id}/inventory-photos/{draft_id}",
    response_model=InventoryPhotoDraft,
)
def get_inventory_photo(
    household_id: str,
    draft_id: str,
    photos: Annotated[InventoryPhotoService, Depends(get_inventory_photos)],
) -> InventoryPhotoDraft:
    return photos.get_draft(household_id, draft_id)


@router.get(
    "/households/{household_id}/inventory-photos/{draft_id}/image",
    response_class=Response,
    responses={200: {"content": {"image/*": {}}}},
)
def get_inventory_photo_image(
    household_id: str,
    draft_id: str,
    photos: Annotated[InventoryPhotoService, Depends(get_inventory_photos)],
) -> Response:
    content, media_type = photos.get_image(household_id, draft_id)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/households/{household_id}/inventory-photos/{draft_id}/confirm",
    response_model=InventoryPhotoConfirmResponse,
)
def confirm_inventory_photo(
    household_id: str,
    draft_id: str,
    payload: ConfirmInventoryPhotoRequest,
    photos: Annotated[InventoryPhotoService, Depends(get_inventory_photos)],
) -> InventoryPhotoConfirmResponse:
    return photos.confirm(household_id, draft_id, payload)


@router.post(
    "/households/{household_id}/inventory-photos/{draft_id}/discard",
    response_model=InventoryPhotoDraft,
)
def discard_inventory_photo(
    household_id: str,
    draft_id: str,
    photos: Annotated[InventoryPhotoService, Depends(get_inventory_photos)],
) -> InventoryPhotoDraft:
    return photos.discard(household_id, draft_id)