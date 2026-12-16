"""Contracts for printable household plan PDF exports (P1, FR-H-16)."""

from __future__ import annotations

import re
from dataclasses import dataclass

PDF_MEDIA_TYPE = "application/pdf"
PDF_SCHEMA_VERSION = "p1-plan-pdf-v1"
SHARED_PDF_FILENAME = "shiheng-shared-plan.pdf"
_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class ExportedDocument:
    filename: str
    media_type: str
    content: bytes


def safe_filename_component(value: str) -> str:
    """Keep exported filenames ASCII and free of path/header control characters."""
    cleaned = _SAFE_FILENAME.sub("-", value).strip(".-")
    return cleaned[:64] or "plan"


def plan_export_filename(plan_id: str, version: int) -> str:
    return f"shiheng-plan-{safe_filename_component(plan_id)}-v{version}.pdf"