from __future__ import annotations

import io
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pypdf import PdfReader

from shiheng.application.canteen_report_export import CanteenReportExportService
from shiheng.application.canteen_report_service import CanteenReportService
from shiheng.application.export_contracts import (
    CANTEEN_REPORT_PDF_SCHEMA_VERSION,
    PDF_MEDIA_TYPE,
)
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.models import (
    CanteenReport,
    CanteenViolation,
    ConflictDiagnosis,
)
from shiheng.infrastructure.canteen_report_repository import (
    SqlAlchemyCanteenReportRepository,
)
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import CanteenReportRow
from shiheng.shared.errors import NotFoundError


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "".join("".join((page.extract_text() or "") for page in reader.pages).split())


def _pages_text(content: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(content))
    return [page.extract_text() or "" for page in reader.pages]


def _db_state(db_path: Path) -> tuple[int, str]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT COUNT(*), payload FROM {CanteenReportRow.__tablename__}"
        ).fetchall()
    assert len(rows) == 1
    return int(rows[0][0]), str(rows[0][1])


def test_canteen_pdf_export_full_report_read_only_and_reproducible() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-canteen-pdf-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        repository = SqlAlchemyCanteenReportRepository(database)
        catalog = load_canteen_catalog()
        service = CanteenReportService(
            catalog,
            repository,
            default_time_limit_s=5.0,
            solver_workers=4,
        )
        report = service.generate(catalog.canteen.id)
        assert report.status == "ok"
        summary = report.summary
        assert summary is not None
        assert report.consistent is True
        assert report.violations == []
        before = _db_state(db_path)

        export = CanteenReportExportService(service)
        document = export.export_report(report.id)

        assert document.filename == f"shiheng-canteen-report-{report.id}.pdf"
        assert document.media_type == PDF_MEDIA_TYPE
        assert document.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(document.content))
        assert reader.metadata is not None
        assert reader.metadata.title == f"食衡 食堂 {summary.days} 天菜单报告"
        assert reader.metadata.author == "食衡"
        assert reader.metadata.subject == CANTEEN_REPORT_PDF_SCHEMA_VERSION
        assert len(reader.pages) >= 8
        for page in reader.pages:
            assert round(float(page.mediabox.width), 2) == 595.28
            assert round(float(page.mediabox.height), 2) == 841.89

        text = _text(document.content)
        compact_canteen = "".join(catalog.canteen.name.split())
        for expected in (
            "食衡·食堂28天菜单报告",
            f"食堂：{compact_canteen}（{catalog.canteen.id}）",
            f"报告编号：{report.id}",
            "状态：通过（ok）",
            f"报告版本：{report.report_version}",
            f"数据版本：{report.data_version}",
            "合成数据：是",
            "求解状态：optimal（最优解）",
            f"求解耗时：{report.solve_ms}ms",
            f"目标函数值：{report.objective_millicents}（millicents）",
            "独立校验：违规0项",
            "报告一致性：6/6通过（一致）",
            "报告摘要",
            "套餐天数",
            "28天",
            "就餐人数",
            "800人",
            f"{summary.entries}道次",
            f"{summary.unique_dishes}种",
            f"¥{summary.total_cost_cents / 100:.2f}",
            f"¥{summary.total_budget_cents / 100:.2f}",
            f"{summary.budget_utilization * 100:.2f}%",
            f"¥{summary.per_diner_day_cost_cents / 100:.2f}",
            f"{summary.nutrition_checks}项",
            (
                f"{summary.nutrition_passed}/{summary.nutrition_checks}"
                f"（{summary.nutrition_pass_rate * 100:.2f}%）"
            ),
            f"{summary.capacity_checks}项",
            f"{summary.packaging_items}项",
            f"{summary.packaging_packs}包",
            f"¥{summary.packaging_cost_cents / 100:.2f}",
            f"{summary.waste_g:g}g",
            f"{summary.waste_rate * 100:.2f}%",
            "28天菜单",
            "单份(¥)",
            "营养报告",
            "营养标准（每餐每人）",
            "逐餐营养与达标（每餐每人）",
            "全部营养窗口通过，0项未达标",
            "成本报告",
            "当日总成本(¥)",
            "采购包装与浪费",
            "产能与工时",
            f"共{summary.capacity_checks}项餐次产能/工时检查",
            "约束与一致性",
            "独立校验器违规：0项",
            "不构成医疗或营养诊疗建议",
        ):
            assert expected in text, expected

        dish_names = {
            dish.name
            for day in report.menu
            for meal in day.meals
            for dish in meal.dishes
        }
        for name in dish_names:
            assert "".join(name.split()) in text, name
        for nutrient in (
            "energy_kcal",
            "protein_g",
            "fat_g",
            "carbs_g",
            "fiber_g",
            "sodium_mg",
            "calcium_mg",
            "iron_mg",
            "vitamin_c_mg",
        ):
            assert f"{nutrient}）" in text, nutrient
        first_check = report.nutrition_checks[0]
        actual_text = f"{first_check.actual:.4f}".rstrip("0").rstrip(".")
        assert actual_text in text
        for item in report.packaging:
            assert "".join(item.name.split()) in text, item.name
        for check in report.consistency_checks:
            assert check.name in text, check.name
        first_day = min(report.menu, key=lambda day: day.day)
        assert f"{first_day.cost_cents / 100:.2f}" in text
        first_capacity = min(
            report.capacity, key=lambda row: (row.day, row.max_servings)
        )
        assert str(first_capacity.max_servings) in text

        after = _db_state(db_path)
        assert after == before
        second = export.export_report(report.id)
        assert _pages_text(second.content) == _pages_text(document.content)
        assert _db_state(db_path) == before

        with pytest.raises(NotFoundError, match="unknown canteen report: creport-missing"):
            export.export_report("creport-missing")
        assert _db_state(db_path) == before
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_canteen_pdf_export_conflict_report_has_no_fabricated_menu_or_numbers() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-canteen-pdf-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        repository = SqlAlchemyCanteenReportRepository(database)
        report = CanteenReport(
            id="creport-conflict",
            canteen_id="canteen-800",
            canteen_name="示例企业食堂（合成 800 人）",
            status="infeasible",
            created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
            report_version="1.0",
            data_version="canteen-fixture-2026.12",
            synthetic=True,
            solver_status="infeasible",
            solve_ms=34,
            objective_millicents=0,
            summary=None,
            menu=[],
            nutrition_checks=[],
            capacity=[],
            packaging=[],
            violations=[
                CanteenViolation(
                    code="HARD_CONSTRAINTS_INFEASIBLE",
                    message="预算与营养不可同时满足",
                    day=1,
                    meal="lunch",
                )
            ],
            consistency_checks=[],
            consistent=False,
            conflict_diagnosis=ConflictDiagnosis(
                solver_status="infeasible",
                conflict_groups=("cost",),
                probes=[
                    {
                        "relax": "cost",
                        "result": "feasible",
                        "status": "optimal",
                        "wall_ms": 12,
                    }
                ],
                message="放宽「预算」后可解",
            ),
        )
        repository.add(report)
        service = CanteenReportService(
            load_canteen_catalog(),
            repository,
            default_time_limit_s=5.0,
            solver_workers=1,
        )
        export = CanteenReportExportService(service)
        before = _db_state(db_path)

        document = export.export_report("creport-conflict")
        after = _db_state(db_path)
        assert after == before
        assert document.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(document.content))
        assert reader.metadata is not None
        assert reader.metadata.title == "食衡 食堂菜单报告（已证明无解）"
        text = _text(document.content)

        for expected in (
            "食衡·食堂菜单报告（无可行菜单）",
            "报告编号：creport-conflict",
            "状态：已证明无解（infeasible）",
            "未返回菜单、成本与营养快照",
            "HARD_CONSTRAINTS_INFEASIBLE",
            "预算与营养不可同时满足",
            "预算（cost）",
            "放宽「预算」后可解",
            "无一致性检查数据",
            "不构成医疗或营养诊疗建议",
        ):
            assert expected in text, expected
        for forbidden in ("报告摘要", "28天菜单", "菜单道次", "总成本", "营养达标", "¥"):
            assert forbidden not in text

        second = export.export_report("creport-conflict")
        assert _pages_text(second.content) == _pages_text(document.content)
        assert _db_state(db_path) == before
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)