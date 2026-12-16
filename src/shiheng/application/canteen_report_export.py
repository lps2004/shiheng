"""Read-only canteen report PDF export use case (P1, FR-C-13)."""

from __future__ import annotations

from shiheng.application.canteen_report_pdf import render_canteen_report_pdf
from shiheng.application.canteen_report_service import CanteenReportService
from shiheng.application.export_contracts import (
    PDF_MEDIA_TYPE,
    ExportedDocument,
    canteen_report_export_filename,
)


class CanteenReportExportService:
    def __init__(self, reports: CanteenReportService) -> None:
        self._reports = reports

    def export_report(self, report_id: str) -> ExportedDocument:
        report = self._reports.get(report_id)
        return ExportedDocument(
            filename=canteen_report_export_filename(report.id),
            media_type=PDF_MEDIA_TYPE,
            content=render_canteen_report_pdf(report),
        )