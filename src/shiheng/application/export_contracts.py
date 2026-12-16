"""Contracts for read-only printable PDF exports (FR-H-16 plans, FR-C-13 canteen)."""

from __future__ import annotations

import re
from dataclasses import dataclass

PDF_MEDIA_TYPE = "application/pdf"
PDF_SCHEMA_VERSION = "p1-plan-pdf-v1"
CANTEEN_REPORT_PDF_SCHEMA_VERSION = "p1-canteen-report-pdf-v1"
SHARED_PDF_FILENAME = "shiheng-shared-plan.pdf"
_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class ExportedDocument:
    filename: str
    media_type: str
    content: bytes


def safe_filename_component(value: str, *, fallback: str = "plan") -> str:
    """Keep exported filenames ASCII and free of path/header control characters."""
    cleaned = _SAFE_FILENAME.sub("-", value).strip(".-")
    return cleaned[:64] or fallback


def plan_export_filename(plan_id: str, version: int) -> str:
    return f"shiheng-plan-{safe_filename_component(plan_id)}-v{version}.pdf"


def canteen_report_export_filename(report_id: str) -> str:
    safe = safe_filename_component(report_id, fallback="report")
    return f"shiheng-canteen-report-{safe}.pdf"