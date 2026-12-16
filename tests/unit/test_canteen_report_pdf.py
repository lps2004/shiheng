from __future__ import annotations

import io
from datetime import UTC, datetime

from pypdf import PdfReader

from shiheng.application.canteen_report_pdf import render_canteen_report_pdf
from shiheng.application.export_contracts import (
    CANTEEN_REPORT_PDF_SCHEMA_VERSION,
    PDF_MEDIA_TYPE,
    canteen_report_export_filename,
    safe_filename_component,
)
from shiheng.canteen.models import (
    NUTRIENTS,
    CanteenReport,
    CanteenViolation,
    CapacityMealView,
    ConflictDiagnosis,
    ConsistencyCheckView,
    MenuDayView,
    MenuDishView,
    MenuMealView,
    NutritionCheckView,
    PackagingView,
    ReportSummary,
)


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "".join("".join((page.extract_text() or "") for page in reader.pages).split())


def _ok_report() -> CanteenReport:
    checks = []
    for nutrient in NUTRIENTS:
        is_energy = nutrient == "energy_kcal"
        checks.append(
            NutritionCheckView(
                day=1,
                meal="breakfast",
                nutrient=nutrient,
                actual=460.0 if is_energy else 25.0,
                min_value=480.0 if is_energy else 10.0,
                max_value=720.0 if is_energy else None,
                unit="kcal" if is_energy else "g",
                passed=not is_energy,
            )
        )
    return CanteenReport(
        id="creport<test>&1",
        canteen_id="canteen-test",
        canteen_name="测试<食堂>&",
        status="ok",
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
        report_version="1.0",
        data_version="fixture-test",
        synthetic=True,
        solver_status="optimal",
        solve_ms=12,
        objective_millicents=1234567,
        summary=ReportSummary(
            days=1,
            diner_count=100,
            entries=2,
            unique_dishes=2,
            total_cost_cents=123456,
            total_budget_cents=200000,
            budget_utilization=0.61728,
            per_diner_day_cost_cents=1235,
            nutrition_checks=9,
            nutrition_passed=8,
            nutrition_pass_rate=0.8889,
            capacity_checks=1,
            packaging_items=2,
            packaging_packs=5,
            packaging_cost_cents=12345,
            waste_g=120.5,
            waste_rate=0.0123,
        ),
        menu=[
            MenuDayView(
                day=1,
                cost_cents=123456,
                meals=[
                    MenuMealView(
                        meal="breakfast",
                        cost_cents_per_serving=400,
                        nutrition_per_serving={"energy_kcal": 460.0},
                        dishes=[
                            MenuDishView(
                                dish_id="d1",
                                name="番茄<炒蛋>&汤",
                                slot="main",
                                cuisine="chinese",
                                servings=100,
                                cost_cents_per_serving=234,
                                allergens=("egg", "soy"),
                            ),
                            MenuDishView(
                                dish_id="d2",
                                name="燕麦粥",
                                slot="staple",
                                cuisine="western",
                                servings=100,
                                cost_cents_per_serving=166,
                                allergens=(),
                            ),
                        ],
                    )
                ],
            )
        ],
        nutrition_checks=checks,
        capacity=[
            CapacityMealView(
                day=1,
                meal="breakfast",
                dishes=2,
                servings=200,
                max_servings=220,
                labor_minutes=40,
                labor_capacity_minutes=60,
            )
        ],
        packaging=[
            PackagingView(
                food_id="flour",
                name="面粉<特一>&",
                required_g=1000.0,
                pack_size_g=500.0,
                packs=2,
                purchase_g=1000.0,
                waste_g=0.0,
                cost_cents=8000,
            ),
            PackagingView(
                food_id="egg",
                name="鸡蛋",
                required_g=550.0,
                pack_size_g=300.0,
                packs=2,
                purchase_g=600.0,
                waste_g=50.0,
                cost_cents=4345,
            ),
        ],
        violations=[],
        consistency_checks=[
            ConsistencyCheckView(name="menu_cost", passed=True, detail="ok"),
            ConsistencyCheckView(name="nutrition", passed=True, detail="ok"),
        ],
        consistent=True,
    )


def test_canteen_export_filename_and_shared_helper_contract() -> None:
    assert PDF_MEDIA_TYPE == "application/pdf"
    assert CANTEEN_REPORT_PDF_SCHEMA_VERSION == "p1-canteen-report-pdf-v1"
    assert canteen_report_export_filename("creport-abc") == (
        "shiheng-canteen-report-creport-abc.pdf"
    )
    dirty = canteen_report_export_filename("../../报告\n/../ID")
    assert dirty.startswith("shiheng-canteen-report-")
    assert dirty.endswith(".pdf")
    assert "/" not in dirty and "\n" not in dirty and " " not in dirty
    assert canteen_report_export_filename("") == "shiheng-canteen-report-report.pdf"
    long_name = canteen_report_export_filename("x" * 120)
    assert long_name == f"shiheng-canteen-report-{'x' * 64}.pdf"
    assert safe_filename_component("") == "plan"


def test_render_canteen_pdf_ok_escapes_text_and_includes_all_sections() -> None:
    report = _ok_report()
    content = render_canteen_report_pdf(report)

    assert content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(content))
    assert reader.metadata is not None
    assert reader.metadata.title == "食衡 食堂 1 天菜单报告"
    assert reader.metadata.author == "食衡"
    assert reader.metadata.subject == CANTEEN_REPORT_PDF_SCHEMA_VERSION
    assert len(reader.pages) >= 2
    for page in reader.pages:
        assert round(float(page.mediabox.width), 2) == 595.28
        assert round(float(page.mediabox.height), 2) == 841.89

    text = _text(content)
    for expected in (
        "食衡·食堂1天菜单报告",
        "canteen-test",
        "creport<test>&1",
        "报告摘要",
        "套餐天数",
        "1天",
        "¥1234.56",
        "¥2000.00",
        "61.73%",
        "¥12.35",
        "9项",
        "8/9（88.89%）",
        "番茄<炒蛋>&汤",
        "蛋、大豆",
        "1天菜单",
        "营养标准（每餐每人）",
        "未达标明细（1项）",
        "能量（energy_kcal）",
        "低于下限20kcal",
        "成本报告",
        "采购包装与浪费",
        "面粉<特一>&",
        "产能与工时",
        "约束与一致性",
        "2/2通过（一致）",
        "不构成医疗或营养诊疗建议",
    ):
        assert expected in text, expected
    for forbidden in ("全部营养窗口通过", "无一致性检查数据"):
        assert forbidden not in text


def test_render_canteen_pdf_conflict_does_not_fabricate_menu_or_numbers() -> None:
    report = CanteenReport(
        id="creport-conflict",
        canteen_id="canteen-test",
        canteen_name="测试食堂",
        status="infeasible",
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
        report_version="1.0",
        data_version="fixture-test",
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
                message="预算<过紧>&营养不可同时满足",
                day=1,
                meal="lunch",
                detail={"group": "cost"},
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
                },
                {
                    "relax": "nutrition",
                    "result": "infeasible",
                    "violations": ["NUTRITION_WINDOW_VIOLATED"],
                    "wall_ms": 7,
                },
            ],
            message="放宽「预算」后可解",
        ),
    )

    content = render_canteen_report_pdf(report)

    reader = PdfReader(io.BytesIO(content))
    assert reader.metadata is not None
    assert reader.metadata.title == "食衡 食堂菜单报告（已证明无解）"
    assert reader.metadata.subject == CANTEEN_REPORT_PDF_SCHEMA_VERSION
    assert len(reader.pages) >= 1
    text = _text(content)
    for expected in (
        "食衡·食堂菜单报告（无可行菜单）",
        "状态：已证明无解（infeasible）",
        "未返回菜单、成本与营养快照",
        "HARD_CONSTRAINTS_INFEASIBLE",
        "预算<过紧>&营养不可同时满足",
        "预算（cost）",
        "放宽「预算」后可解",
        "NUTRITION_WINDOW_VIOLATED",
        "无一致性检查数据",
        "不构成医疗或营养诊疗建议",
    ):
        assert expected in text, expected
    for forbidden in ("报告摘要", "菜单道次", "总成本", "营养达标", "¥"):
        assert forbidden not in text