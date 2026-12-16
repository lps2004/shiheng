"""Print-ready A4 PDF rendering for household plans (P1, FR-H-16).

Owner export renders from the stored Plan + Catalog household summary.
Public export renders *only* from SharedPlanView (the G15 whitelist), so it
cannot accidentally include household/member/allergy/budget/plan identifiers.
Chinese text uses ReportLab's built-in STSong-Light CID font (no external
font file required on CI); tests parse the resulting PDFs with pypdf.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from shiheng.application.export_contracts import PDF_SCHEMA_VERSION
from shiheng.application.pdf_layout import (
    PdfStyles,
    build_pdf,
    table_style,
)
from shiheng.application.pdf_layout import format_time as _format_time
from shiheng.application.pdf_layout import heading as _heading
from shiheng.application.pdf_layout import section_title as _section_title
from shiheng.application.share_contracts import SharedPlanView
from shiheng.catalog.models import Household
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import MEALS, SLOTS, Plan

_MEAL_LABELS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
_SLOT_LABELS = {"main": "主菜", "side": "配菜", "staple": "主食"}
_STATUS_LABELS = {"optimal": "最优解", "feasible": "可行解（时限内）"}
_MEAL_ORDER = {meal: index for index, meal in enumerate(MEALS)}
_SLOT_ORDER = {slot: index for index, slot in enumerate(SLOTS)}
_Styles = PdfStyles


def _table_style() -> TableStyle:
    return table_style()


def _build_pdf(
    story: list[object],
    *,
    title: str,
    footer_label: str,
) -> bytes:
    return build_pdf(
        story,
        title=title,
        footer_label=footer_label,
        subject=PDF_SCHEMA_VERSION,
    )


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