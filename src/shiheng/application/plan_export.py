"""Read-only PDF export service for household plans and shared plan links."""

from __future__ import annotations

from shiheng.application.export_contracts import (
    PDF_MEDIA_TYPE,
    SHARED_PDF_FILENAME,
    ExportedDocument,
    plan_export_filename,
)
from shiheng.application.plan_pdf import render_plan_pdf, render_shared_plan_pdf
from shiheng.application.planning_service import PlanningService
from shiheng.application.share_service import PlanShareService
from shiheng.catalog.repository import Catalog


class PlanExportService:
    """Thin read-only coordinator: no database writes and no new persistence."""

    def __init__(
        self,
        catalog: Catalog,
        planning: PlanningService,
        share: PlanShareService,
    ) -> None:
        self._catalog = catalog
        self._planning = planning
        self._share = share

    def export_plan(self, plan_id: str) -> ExportedDocument:
        plan = self._planning.get(plan_id)
        household = self._catalog.households.get(plan.household_id)
        content = render_plan_pdf(
            catalog=self._catalog,
            plan=plan,
            household=household,
        )
        return ExportedDocument(
            filename=plan_export_filename(plan.id, plan.version),
            media_type=PDF_MEDIA_TYPE,
            content=content,
        )

    def export_shared_plan(self, token: str) -> ExportedDocument:
        view = self._share.resolve_public(token)
        return ExportedDocument(
            filename=SHARED_PDF_FILENAME,
            media_type=PDF_MEDIA_TYPE,
            content=render_shared_plan_pdf(view),
        )