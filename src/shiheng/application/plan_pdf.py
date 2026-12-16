"""Print-ready A4 PDF rendering for household plans (P1, FR-H-16).

Owner export renders from the stored Plan + Catalog household summary.
Public export renders *only* from SharedPlanView (the G15 whitelist), so it
cannot accidentally include household/member/allergy/budget/plan identifiers.
Chinese text uses ReportLab's built-in STSong-Light CID font (no external
font file required on CI); tests parse the resulting PDFs with pypdf.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import UTC, datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from shiheng.application.export_contracts import PDF_SCHEMA_VERSION
from shiheng.application.share_contracts import SharedPlanView
from shiheng.catalog.models import Household
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import MEALS, SLOTS, Plan

FONT_NAME = "STSong-Light"
_MARGIN = 36.0
_CONTENT_WIDTH = A4[0] - 2 * _MARGIN
_MEAL_LABELS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
_SLOT_LABELS = {"main": "主菜", "side": "配菜", "staple": "主食"}
_STATUS_LABELS = {"optimal": "最优解", "feasible": "可行解（时限内）"}
_MEAL_ORDER = {meal: index for index, meal in enumerate(MEALS)}
_SLOT_ORDER = {slot: index for index, slot in enumerate(SLOTS)}
_INK = colors.HexColor("#0f172a")
_MUTED = colors.HexColor("#475569")
_LINE = colors.HexColor("#cbd5e1")
_HEADER_BG = colors.HexColor("#0f172a")
_ZEBRA = colors.HexColor("#f8fafc")


def _ensure_font() -> None:
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(FONT_NAME))


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _format_time(value: datetime) -> str:
    return f"{_as_utc(value):%Y-%m-%d %H:%M} UTC"


class _Styles:
    def __init__(self) -> None:
        _ensure_font()
        self.title = ParagraphStyle(
            "ShihengPdfTitle",
            fontName=FONT_NAME,
            fontSize=19,
            leading=25,
            textColor=_INK,
            spaceAfter=4,
        )
        self.subtitle = ParagraphStyle(
            "ShihengPdfSubtitle",
            fontName=FONT_NAME,
            fontSize=9,
            leading=13,
            textColor=_MUTED,
            spaceAfter=10,
        )
        self.meta = ParagraphStyle(
            "ShihengPdfMeta",
            fontName=FONT_NAME,
            fontSize=9.5,
            leading=14,
            textColor=_INK,
            wordWrap="CJK",
        )
        self.section = ParagraphStyle(
            "ShihengPdfSection",
            fontName=FONT_NAME,
            fontSize=12,
            leading=16,
            textColor=_INK,
            spaceBefore=8,
            spaceAfter=5,
        )
        self.body = ParagraphStyle(
            "ShihengPdfBody",
            fontName=FONT_NAME,
            fontSize=9,
            leading=13,
            textColor=_INK,
            wordWrap="CJK",
        )
        self.cell = ParagraphStyle(
            "ShihengPdfCell",
            fontName=FONT_NAME,
            fontSize=8.5,
            leading=11,
            textColor=_INK,
            wordWrap="CJK",
        )
        self.note = ParagraphStyle(
            "ShihengPdfNote",
            fontName=FONT_NAME,
            fontSize=8,
            leading=12,
            textColor=_MUTED,
            wordWrap="CJK",
            spaceBefore=6,
        )


def _table_style(header_bg: colors.Color = _HEADER_BG) -> TableStyle:
    return TableStyle(
        [
            ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("LEADING", (0, 0), (-1, -1), 11),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BACKGROUND", (0, 0), (-1, 0), header_bg),
            ("TEXTCOLOR", (0, 1), (-1, -1), _INK),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ZEBRA]),
            ("GRID", (0, 0), (-1, -1), 0.25, _LINE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]
    )


def _footer(label: str) -> Callable[[Canvas, SimpleDocTemplate], None]:
    def draw(canvas: Canvas, doc: SimpleDocTemplate) -> None:
        canvas.saveState()
        canvas.setStrokeColor(_LINE)
        canvas.setLineWidth(0.5)
        canvas.line(_MARGIN, 31, A4[0] - _MARGIN, 31)
        canvas.setFillColor(_MUTED)
        canvas.setFont(FONT_NAME, 8)
        canvas.drawString(_MARGIN, 19, f"食衡 · {label} · 只读打印版")
        canvas.drawRightString(A4[0] - _MARGIN, 19, f"第 {doc.page} 页")
        canvas.restoreState()

    return draw


def _build_pdf(
    story: list[object],
    *,
    title: str,
    footer_label: str,
) -> bytes:
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=40,
        bottomMargin=44,
        title=title,
        author="食衡",
        subject=PDF_SCHEMA_VERSION,
        creator="shiheng",
    )
    footer = _footer(footer_label)
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _heading(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text), style)


def _section_title(text: str, styles: _Styles) -> Paragraph:
    return Paragraph(escape(text), styles.section)


def _owner_story(
    catalog: Catalog,
    plan: Plan,
    household: Household | None,
    styles: _Styles,
) -> list[object]:
    household_name = household.name if household is not None else plan.household_id
    member_count = len(household.members) if household is not None else 0
    currency = household.currency if household is not None else "CNY"
    budget = float(household.weekly_budget_cny) if household is not None else None
    status_label = _STATUS_LABELS.get(plan.status, plan.status)
    grocery = plan.grocery
    within_budget = "未知"
    if grocery is not None:
        within_budget = "是" if grocery.within_budget else "否"

    story: list[object] = [
        _heading("食衡 · 家庭周计划", styles.title),
        _heading(
            f"导出格式 {PDF_SCHEMA_VERSION} · 只读打印版 · 请按 A4 双面打印",
            styles.subtitle,
        ),
        _heading(
            f"家庭：{household_name}（{member_count} 人）    币种：{currency}"
            + (f"    周预算：¥{budget:.2f}" if budget is not None else ""),
            styles.meta,
        ),
        _heading(
            f"计划编号：{plan.id}    版本：v{plan.version}    状态：{status_label}    "
            f"创建时间：{_format_time(plan.created_at)}",
            styles.meta,
        ),
        _heading(
            f"计划总成本：¥{plan.total_cost_cny:.2f}    预算内：{within_budget}    "
            f"偏好记忆版本：{f'v{plan.preference_revision}' if plan.preference_revision else '无'}",
            styles.meta,
        ),
    ]
    if plan.parent_plan_id:
        story.append(_heading(f"父计划：{plan.parent_plan_id}", styles.meta))
    story.append(Spacer(1, 6))

    story.append(_section_title("一周菜单", styles))
    menu_rows: list[list[object]] = [
        ["天", "餐次", "餐段", "菜名", "份数", "成本(¥)"]
    ]
    for day in sorted(plan.days, key=lambda item: item.day):
        items = sorted(
            day.items,
            key=lambda item: (
                _MEAL_ORDER.get(item.meal, 99),
                _SLOT_ORDER.get(item.slot, 99),
            ),
        )
        for item in items:
            recipe = catalog.recipes.get(item.recipe_id)
            recipe_name = recipe.name if recipe is not None else item.recipe_id
            menu_rows.append(
                [
                    f"第 {day.day} 天",
                    _MEAL_LABELS.get(item.meal, item.meal),
                    _SLOT_LABELS.get(item.slot, item.slot),
                    Paragraph(escape(recipe_name), styles.cell),
                    f"{item.servings:g}",
                    f"¥{item.cost_cents / 100:.2f}",
                ]
            )
    menu_table = Table(
        menu_rows,
        colWidths=[38, 42, 42, 281, 45, 75],
        repeatRows=1,
    )
    menu_table.setStyle(_table_style())
    story.append(menu_table)

    story.append(_section_title("采购清单", styles))
    if grocery is None or not grocery.items:
        story.append(_heading("无采购清单数据。", styles.body))
    else:
        story.append(
            _heading(
                f"采购合计：¥{grocery.total_cost_cny:.2f}    "
                f"周预算：¥{grocery.budget_cents / 100:.2f}    "
                f"是否在预算内：{'是' if grocery.within_budget else '否'}",
                styles.body,
            )
        )
        story.append(Spacer(1, 4))
        grocery_rows: list[list[object]] = [
            ["类别", "食材", "采购量(g)", "包装", "成本(¥)"]
        ]
        for row in sorted(grocery.items, key=lambda item: (item.category, item.name, item.food_id)):
            pack = (
                f"{row.pack_count}×{row.pack_size_g:g}g"
                if row.pack_size_g > 0
                else "-"
            )
            grocery_rows.append(
                [
                    row.category,
                    Paragraph(escape(row.name), styles.cell),
                    f"{row.purchase_g:g}",
                    pack,
                    f"¥{row.cost_cents / 100:.2f}",
                ]
            )
        grocery_table = Table(
            grocery_rows,
            colWidths=[70, 233, 95, 70, 55],
            repeatRows=1,
        )
        grocery_table.setStyle(_table_style())
        story.append(grocery_table)

    story.append(
        _heading(
            "说明：本计划由食衡求解器生成并经独立校验器验证；导出文件为只读打印版，"
            "仅供家庭采购与烹饪参考，不构成医疗或营养诊疗建议。",
            styles.note,
        )
    )
    return story


def render_plan_pdf(
    *,
    catalog: Catalog,
    plan: Plan,
    household: Household | None,
) -> bytes:
    """Render the owner-facing printable PDF for one stored plan."""
    styles = _Styles()
    story = _owner_story(catalog, plan, household, styles)
    return _build_pdf(
        story,
        title=f"食衡 家庭周计划 v{plan.version}",
        footer_label="家庭周计划",
    )


def _shared_story(view: SharedPlanView, styles: _Styles) -> list[object]:
    story: list[object] = [
        _heading("食衡 · 共享家庭周计划", styles.title),
        _heading(
            f"导出格式 {PDF_SCHEMA_VERSION} · 只读打印版 · 请按 A4 双面打印",
            styles.subtitle,
        ),
        _heading(
            f"计划版本：v{view.plan_version}    币种：{view.currency}    "
            f"总成本：¥{view.total_cost_cny:.2f}",
            styles.meta,
        ),
        _heading(
            f"共享链接到期时间：{_format_time(view.expires_at)}",
            styles.meta,
        ),
        Spacer(1, 6),
        _section_title("一周菜单", styles),
    ]
    menu_rows: list[list[object]] = [
        ["天", "餐次", "餐段", "菜名", "份数", "成本(¥)"]
    ]
    for day in sorted(view.days, key=lambda item: item.day):
        items = sorted(
            day.items,
            key=lambda item: (
                _MEAL_ORDER.get(item.meal, 99),
                _SLOT_ORDER.get(item.slot, 99),
            ),
        )
        for item in items:
            menu_rows.append(
                [
                    f"第 {day.day} 天",
                    _MEAL_LABELS.get(item.meal, item.meal),
                    _SLOT_LABELS.get(item.slot, item.slot),
                    Paragraph(escape(item.recipe_name), styles.cell),
                    f"{item.servings:g}",
                    f"¥{item.cost_cny:.2f}",
                ]
            )
    menu_table = Table(
        menu_rows,
        colWidths=[38, 42, 42, 281, 45, 75],
        repeatRows=1,
    )
    menu_table.setStyle(_table_style())
    story.append(menu_table)

    story.append(_section_title("采购清单", styles))
    if not view.grocery:
        story.append(_heading("无采购清单数据。", styles.body))
    else:
        grocery_total = sum(item.cost_cny for item in view.grocery)
        story.append(
            _heading(f"采购合计：¥{grocery_total:.2f}", styles.body)
        )
        story.append(Spacer(1, 4))
        grocery_rows: list[list[object]] = [
            ["类别", "食材", "采购量(g)", "包装", "成本(¥)"]
        ]
        for row in sorted(view.grocery, key=lambda item: (item.category, item.name)):
            pack = (
                f"{row.pack_count}×{row.pack_size_g:g}g"
                if row.pack_size_g > 0
                else "-"
            )
            grocery_rows.append(
                [
                    row.category,
                    Paragraph(escape(row.name), styles.cell),
                    f"{row.purchase_g:g}",
                    pack,
                    f"¥{row.cost_cny:.2f}",
                ]
            )
        grocery_table = Table(
            grocery_rows,
            colWidths=[70, 233, 95, 70, 55],
            repeatRows=1,
        )
        grocery_table.setStyle(_table_style())
        story.append(grocery_table)

    story.append(
        _heading(
            "说明：本文件仅包含共享链接允许公开的菜单与采购摘要，"
            "不构成医疗或营养诊疗建议。",
            styles.note,
        )
    )
    return story


def render_shared_plan_pdf(view: SharedPlanView) -> bytes:
    """Render the public PDF strictly from the whitelisted public projection."""
    styles = _Styles()
    story = _shared_story(view, styles)
    return _build_pdf(
        story,
        title=f"食衡 共享家庭周计划 v{view.plan_version}",
        footer_label="共享家庭周计划",
    )