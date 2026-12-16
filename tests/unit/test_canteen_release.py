from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError as PydanticValidationError
from pypdf import PdfReader

from shiheng.application.canteen_report_pdf import render_canteen_report_pdf
from shiheng.canteen.adjustments import snapshot_from_catalog
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.models import CanteenReport, ReportSummary
from shiheng.canteen.release import CanteenPublishRequest


def _base_report() -> CanteenReport:
    catalog = load_canteen_catalog()
    return CanteenReport(
        id="creport-release-unit",
        canteen_id=catalog.canteen.id,
        canteen_name=catalog.canteen.name,
        status="ok",
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
        data_version=catalog.canteen.data_version,
        synthetic=catalog.canteen.synthetic,
        solver_status="optimal",
        solve_ms=10,
        objective_millicents=0,
        summary=ReportSummary(
            days=catalog.canteen.days,
            diner_count=catalog.canteen.diner_count,
            entries=0,
            unique_dishes=0,
            total_cost_cents=0,
            total_budget_cents=catalog.canteen.total_budget_cents,
            budget_utilization=0.0,
            per_diner_day_cost_cents=0,
            nutrition_checks=0,
            nutrition_passed=0,
            nutrition_pass_rate=1.0,
            capacity_checks=0,
            packaging_items=0,
            packaging_packs=0,
            packaging_cost_cents=0,
            waste_g=0.0,
            waste_rate=0.0,
        ),
        menu=[],
        consistent=True,
        parameters=snapshot_from_catalog(catalog),
    )


def _pdf_text(report: CanteenReport) -> str:
    content = render_canteen_report_pdf(report)
    reader = PdfReader(io.BytesIO(content))
    return "".join(
        "".join((page.extract_text() or "") for page in reader.pages).split()
    )


def test_publish_request_trims_note_and_forbids_extra_fields() -> None:
    assert CanteenPublishRequest().note is None
    assert CanteenPublishRequest.model_validate({"note": "  复核通过  "}).note == (
        "复核通过"
    )
    assert CanteenPublishRequest.model_validate({"note": " \n\t "}).note is None
    assert CanteenPublishRequest.model_validate({"note": "备" * 200}).note == "备" * 200

    with pytest.raises(PydanticValidationError):
        CanteenPublishRequest.model_validate({"note": "备" * 201})
    with pytest.raises(PydanticValidationError):
        CanteenPublishRequest.model_validate({"note": "ok", "extra": 1})
    with pytest.raises(PydanticValidationError):
        CanteenPublishRequest.model_validate({"note": 123})


def test_legacy_report_payload_defaults_to_unlocked_publication_fields() -> None:
    report = _base_report()
    legacy_payload = report.model_dump(mode="json")
    for field in ("published_at", "locked", "publication_note"):
        legacy_payload.pop(field, None)

    loaded = CanteenReport.model_validate(legacy_payload)

    assert loaded.locked is False
    assert loaded.published_at is None
    assert loaded.publication_note is None


def test_pdf_shows_draft_and_locked_publication_lines_with_escaped_note() -> None:
    report = _base_report()
    draft_text = _pdf_text(report)
    assert "发布状态：未发布（草稿）" in draft_text
    assert "已发布并锁定" not in draft_text
    assert "发布备注" not in draft_text

    locked = report.model_copy(
        update={
            "locked": True,
            "published_at": datetime(2026, 12, 16, 13, 45, tzinfo=UTC),
            "publication_note": "复核 <通过> & 归档",
        }
    )
    locked_text = _pdf_text(locked)
    assert "发布状态：已发布并锁定" in locked_text
    assert "发布时间：2026-12-1613:45" in locked_text
    assert "发布备注：复核<通过>&归档" in locked_text
    assert "未发布（草稿）" not in locked_text