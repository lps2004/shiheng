"""Read-only plan share link endpoints (P1, FR-H-16)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from shiheng.api.deps import get_export, get_share
from shiheng.api.pdf_response import export_response
from shiheng.application.export_contracts import PDF_MEDIA_TYPE
from shiheng.application.plan_export import PlanExportService
from shiheng.application.share_contracts import (
    SharedPlanView,
    ShareLinkCreated,
    ShareLinkCreateRequest,
    ShareLinkSummary,
)
from shiheng.application.share_service import PlanShareService

router = APIRouter(prefix="/api/v1", tags=["sharing"])


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


@router.post(
    "/plans/{plan_id}/share-links",
    response_model=ShareLinkCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_share_link(
    plan_id: str,
    response: Response,
    share: Annotated[PlanShareService, Depends(get_share)],
    payload: ShareLinkCreateRequest | None = None,
) -> ShareLinkCreated:
    created = share.create(
        plan_id,
        expires_in_days=payload.expires_in_days if payload is not None else None,
    )
    _no_store(response)
    return created


@router.get(
    "/plans/{plan_id}/share-links",
    response_model=list[ShareLinkSummary],
)
def list_share_links(
    plan_id: str,
    response: Response,
    share: Annotated[PlanShareService, Depends(get_share)],
) -> list[ShareLinkSummary]:
    links = share.list_for_plan(plan_id)
    _no_store(response)
    return links


@router.delete(
    "/households/{household_id}/share-links/{share_id}",
    response_model=ShareLinkSummary,
)
def revoke_share_link(
    household_id: str,
    share_id: str,
    response: Response,
    share: Annotated[PlanShareService, Depends(get_share)],
) -> ShareLinkSummary:
    revoked = share.revoke(household_id, share_id)
    _no_store(response)
    return revoked


@router.get(
    "/shared/plans/{token}",
    response_model=SharedPlanView,
)
def read_shared_plan(
    token: str,
    response: Response,
    share: Annotated[PlanShareService, Depends(get_share)],
) -> SharedPlanView:
    view = share.resolve_public(token)
    _no_store(response)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return view


@router.get(
    "/shared/plans/{token}/export.pdf",
    response_class=Response,
    responses={
        200: {
            "content": {PDF_MEDIA_TYPE: {}},
            "description": "A4 printable plan PDF (public whitelist view)",
        }
    },
)
def export_shared_plan_pdf(
    token: str,
    export: Annotated[PlanExportService, Depends(get_export)],
) -> Response:
    return export_response(export.export_shared_plan(token), public=True)