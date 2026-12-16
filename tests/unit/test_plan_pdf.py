from __future__ import annotations

import io
from datetime import UTC, datetime

from pypdf import PdfReader

from shiheng.application.export_contracts import (
    PDF_MEDIA_TYPE,
    PDF_SCHEMA_VERSION,
    plan_export_filename,
)
from shiheng.application.plan_pdf import render_plan_pdf, render_shared_plan_pdf
from shiheng.application.share_contracts import (
    SHARE_SCHEMA_VERSION,
    SharedGroceryItem,
    SharedPlanDay,
    SharedPlanItem,
    SharedPlanView,
)
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan, PlanDay, PlanItem


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_plan_export_filename_is_ascii_and_safe() -> None:
    assert plan_export_filename("plan-h1-abc", 1) == "shiheng-plan-plan-h1-abc-v1.pdf"
    weird = plan_export_filename('../evil"\r\nname', 12)
    assert weird == "shiheng-plan-evil-name-v12.pdf"
    for char in ('/', "\\", '"', "\r", "\n"):
        assert char not in weird
    assert plan_export_filename("", 1) == "shiheng-plan-plan-v1.pdf"
    assert plan_export_filename("x" * 200, 1).count("x") == 64


def test_render_owner_pdf_with_empty_grocery_and_escaped_metadata(
    catalog: Catalog,
) -> None:
    plan = Plan(
        id="plan-<x>&1",
        household_id="h1",
        days=[
            PlanDay(
                day=1,
                items=[
                    PlanItem(
                        meal="breakfast",
                        slot="main",
                        recipe_id="tomato_egg",
                        servings=1.5,
                        cost_cents=1250,
                    )
                ],
            )
        ],
        status="optimal",
        total_cost_cents=1250,
        solve_ms=12,
        version=2,
        parent_plan_id="plan-old",
        preference_revision=3,
        grocery=None,
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
    )
    household = catalog.household("h1")

    content = render_plan_pdf(catalog=catalog, plan=plan, household=household)

    assert content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(content))
    assert len(reader.pages) == 1
    assert round(float(reader.pages[0].mediabox.width), 2) == 595.28
    assert round(float(reader.pages[0].mediabox.height), 2) == 841.89
    assert reader.metadata is not None
    assert reader.metadata.title == "食衡 家庭周计划 v2"
    assert reader.metadata.author == "食衡"
    assert reader.metadata.subject == PDF_SCHEMA_VERSION

    text = _text(content)
    compact = "".join(text.split())
    for expected in (
        "家庭：两口之家（2人）",
        "周预算：¥500.00",
        "计划编号：plan-<x>&1",
        "版本：v2",
        "状态：最优解",
        "父计划：plan-old",
        "偏好记忆版本：v3",
        "番茄炒蛋",
        "¥12.50",
        "无采购清单数据。",
        "第1页",
        "不构成医疗或营养诊疗建议",
    ):
        assert expected in compact
    assert PDF_MEDIA_TYPE == "application/pdf"


def test_render_shared_pdf_escapes_markup_and_has_no_private_fields() -> None:
    view = SharedPlanView(
        schema_version=SHARE_SCHEMA_VERSION,
        plan_version=2,
        currency="CNY",
        total_cost_cny=23.4,
        days=[
            SharedPlanDay(
                day=1,
                items=[
                    SharedPlanItem(
                        meal="lunch",
                        slot="main",
                        recipe_name="番茄<炒蛋>&汤",
                        servings=1.5,
                        cost_cny=10.0,
                    )
                ],
            )
        ],
        grocery=[
            SharedGroceryItem(
                name="牛奶 & 面包",
                category="dairy",
                purchase_g=500,
                pack_count=1,
                pack_size_g=500,
                cost_cny=13.4,
            )
        ],
        expires_at=datetime(2026, 12, 23, 12, 0, tzinfo=UTC),
    )

    content = render_shared_plan_pdf(view)

    assert content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(content))
    assert reader.metadata is not None
    assert reader.metadata.title == "食衡 共享家庭周计划 v2"
    assert len(reader.pages) == 1
    compact = "".join(_text(content).split())
    for expected in (
        "食衡·共享家庭周计划",
        "计划版本：v2",
        "币种：CNY",
        "总成本：¥23.40",
        "共享链接到期时间：2026-12-2312:00UTC",
        "番茄<炒蛋>&汤",
        "牛奶&面包",
        "采购合计：¥13.40",
        "第1页",
    ):
        assert expected in compact
    for forbidden in ("预算", "过敏原", "家庭：", "计划编号"):
        assert forbidden not in compact