"""FastAPI dependencies bound to application state."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request

from shiheng.ai.intake import IntakeService
from shiheng.ai.preference import PreferenceService
from shiheng.ai.rag import RagService
from shiheng.ai.service import PlanInsightService
from shiheng.ai.vision import InventoryPhotoService
from shiheng.api.config import Settings
from shiheng.application.canteen_report_export import CanteenReportExportService
from shiheng.application.canteen_report_service import (
    CanteenReportService,
    CanteenTaskManager,
)
from shiheng.application.plan_export import PlanExportService
from shiheng.application.planning_service import PlanningService
from shiheng.application.share_service import PlanShareService
from shiheng.canteen.catalog import CanteenCatalog
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database


@dataclass(frozen=True)
class ApiState:
    settings: Settings
    database: Database
    catalog: Catalog
    service: PlanningService
    insights: PlanInsightService
    intake: IntakeService
    preference: PreferenceService
    share: PlanShareService
    export: PlanExportService
    canteen_catalogs: dict[str, CanteenCatalog]
    canteen_services: dict[str, CanteenReportService]
    canteen_exports: dict[str, CanteenReportExportService]
    canteen_tasks: CanteenTaskManager
    rag: RagService
    inventory_photos: InventoryPhotoService


def get_state(request: Request) -> ApiState:
    state = getattr(request.app.state, "api_state", None)
    if not isinstance(state, ApiState):
        raise HTTPException(status_code=503, detail="application not initialized")
    return state


def get_service(request: Request) -> PlanningService:
    return get_state(request).service


def get_insights(request: Request) -> PlanInsightService:
    return get_state(request).insights


def get_intake(request: Request) -> IntakeService:
    return get_state(request).intake


def get_preference(request: Request) -> PreferenceService:
    return get_state(request).preference


def get_share(request: Request) -> PlanShareService:
    return get_state(request).share


def get_export(request: Request) -> PlanExportService:
    return get_state(request).export


def get_rag(request: Request) -> RagService:
    return get_state(request).rag


def get_inventory_photos(request: Request) -> InventoryPhotoService:
    return get_state(request).inventory_photos


def get_catalog(request: Request) -> Catalog:
    return get_state(request).catalog


def get_database(request: Request) -> Database:
    return get_state(request).database