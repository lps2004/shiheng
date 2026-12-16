"""Printable A4 PDF rendering for read-only canteen reports (P1, FR-C-13)."""

from __future__ import annotations

import json
from xml.sax.saxutils import escape

from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Spacer, Table

from shiheng.application.export_contracts import CANTEEN_REPORT_PDF_SCHEMA_VERSION
from shiheng.application.pdf_layout import (
    PdfStyles,
    build_pdf,
    format_time,
    heading,
    section_title,
    table_style,
)
from shiheng.canteen.models import (
    NUTRIENTS,
    CanteenReport,
    ConsistencyCheckView,
    NutritionCheckView,
    PackagingView,
    ReportSummary,
)
from shiheng.planning.models import MEALS

_MEAL_LABELS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
_SLOT_LABELS = {"main": "主菜", "side": "配菜", "staple": "主食"}
_STATUS_LABELS = {
    "ok": "通过",
    "infeasible": "已证明无解",
    "unknown": "未证明 / 求解超时",
}
_SOLVER_STATUS_LABELS = {
    "optimal": "最优解",
    "feasible": "可行解（时限内）",
    "infeasible": "已证明无解",
    "unknown": "未证明",
}
_CUISINE_LABELS = {"chinese": "中", "western": "西"}
_ALLERGEN_LABELS = {
    "soy": "大豆",
    "egg": "蛋",
    "gluten": "麸质",
    "milk": "奶",
    "dairy": "奶",
    "fish": "鱼",
    "peanut": "花生",
    "sesame": "芝麻",
    "shellfish": "贝类",
    "shrimp": "虾",
}
_NUTRIENT_LABELS = {
    "energy_kcal": "能量",
    "protein_g": "蛋白质",
    "fat_g": "脂肪",
    "carbs_g": "碳水",
    "fiber_g": "膳食纤维",
    "sodium_mg": "钠",
    "calcium_mg": "钙",
    "iron_mg": "铁",
    "vitamin_c_mg": "维生素 C",
}
_NUTRIENT_ORDER = {nutrient: index for index, nutrient in enumerate(NUTRIENTS)}
_MEAL_ORDER = {meal: index for index, meal in enumerate(MEALS)}
_CONFLICT_LABELS = {
    "nutrition": "营养窗口",
    "cost": "预算",
    "repetition": "重复限制",
    "cuisine": "菜系连续",
    "capacity": "产能",
    "labor": "工时",
}
_ADJUSTMENT_LABELS = {
    "budget": "预算",
    "standard": "标准",
    "capacity": "产能",
    "dish_swap": "换菜",
}


def _meal_label(meal: str) -> str:
    return _MEAL_LABELS.get(meal, meal)


def _status_label(status: str) -> str:
    return _STATUS_LABELS.get(status, status)


def _solver_label(status: str) -> str:
    return _SOLVER_STATUS_LABELS.get(status, status)


def _conflict_label(group: str) -> str:
    label = _CONFLICT_LABELS.get(group)
    return f"{label}（{group}）" if label else group


def _money(cents: int | None) -> str:
    if cents is None:
        return "—"
    return f"¥{cents / 100:.2f}"


def _pct(rate: float) -> str:
    return f"{rate * 100:.2f}%"


def _num(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def _grams(value: float) -> str:
    return f"{_num(value)} g"


def _allergen_text(allergens: tuple[str, ...]) -> str:
    if not allergens:
        return "—"
    return "、".join(_ALLERGEN_LABELS.get(item, item) for item in allergens)


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text), style)


def _table(
    rows: list[list[object]],
    widths: list[float],
    *,
    font_size: float = 7.0,
    leading: float = 9.0,
    padding: float = 2.0,
) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(table_style(font_size=font_size, leading=leading, padding=padding))
    return table


def _consistency_line(report: CanteenReport) -> str:
    checks = report.consistency_checks
    if not checks:
        return "—"
    passed = sum(1 for check in checks if check.passed)
    return f"{passed}/{len(checks)} 通过（{'一致' if report.consistent else '不一致'}）"


def _meta_story(report: CanteenReport, styles: PdfStyles) -> list[object]:
    synthetic = "是" if report.synthetic else "否"
    lines = [
        f"食堂：{report.canteen_name}（{report.canteen_id}）    报告编号：{report.id}",
        f"修订版本：v{report.version}    父报告：{report.parent_report_id or '—'}",
        (
            f"状态：{_status_label(report.status)}（{report.status}）    "
            f"报告版本：{report.report_version}    数据版本：{report.data_version}    "
            f"合成数据：{synthetic}"
        ),
        (
            f"求解状态：{report.solver_status}（{_solver_label(report.solver_status)}）    "
            f"求解耗时：{report.solve_ms} ms    创建时间：{format_time(report.created_at)}"
        ),
        (
            f"目标函数值：{report.objective_millicents}（millicents）    "
            f"独立校验：违规 {len(report.violations)} 项    "
            f"报告一致性：{_consistency_line(report)}"
        ),
    ]
    if report.locked or report.published_at is not None:
        published_at = (
            format_time(report.published_at)
            if report.published_at is not None
            else "—"
        )
        lines.append(f"发布状态：已发布并锁定    发布时间：{published_at}")
        if report.publication_note:
            lines.append(f"发布备注：{report.publication_note}")
    else:
        lines.append("发布状态：未发布（草稿）")
    return [heading(line, styles.meta) for line in lines]


def _adjustments_story(report: CanteenReport, styles: PdfStyles) -> list[object]:
    if not report.adjustments:
        return []
    rows: list[list[object]] = [["序号", "类型", "调整内容"]]
    for index, item in enumerate(report.adjustments, start=1):
        rows.append(
            [
                str(index),
                _ADJUSTMENT_LABELS.get(item.kind, item.kind),
                _p(item.summary, styles.tiny),
            ]
        )
    return [
        section_title("调整记录", styles),
        heading(
            f"本版本在父报告基础上应用了 {len(report.adjustments)} 项调整。",
            styles.body,
        ),
        Spacer(1, 4),
        _table(rows, [35, 55, 433], font_size=7.2, leading=9.0),
        Spacer(1, 6),
    ]


def _summary_table(summary: ReportSummary, styles: PdfStyles) -> Table:
    rows: list[list[object]] = [
        [
            _p("指标", styles.cell),
            _p("数值", styles.cell),
            _p("指标", styles.cell),
            _p("数值", styles.cell),
        ],
        ["套餐天数", f"{summary.days} 天", "就餐人数", f"{summary.diner_count} 人"],
        ["菜单道次", f"{summary.entries} 道次", "唯一菜品", f"{summary.unique_dishes} 种"],
        ["总成本", _money(summary.total_cost_cents), "总预算", _money(summary.total_budget_cents)],
        [
            "预算使用率",
            _pct(summary.budget_utilization),
            "人均日成本",
            _money(summary.per_diner_day_cost_cents),
        ],
        [
            "营养检查",
            f"{summary.nutrition_checks} 项",
            "营养达标",
            (
                f"{summary.nutrition_passed}/{summary.nutrition_checks}"
                f"（{_pct(summary.nutrition_pass_rate)}）"
            ),
        ],
        ["产能检查", f"{summary.capacity_checks} 项", "包装项数", f"{summary.packaging_items} 项"],
        [
            "包装包数",
            f"{summary.packaging_packs} 包",
            "包装成本",
            _money(summary.packaging_cost_cents),
        ],
        ["包装浪费", _grams(summary.waste_g), "浪费率", _pct(summary.waste_rate)],
    ]
    return _table(rows, [76, 186, 76, 185], font_size=8.0, leading=10.0, padding=2.5)


def _menu_table(report: CanteenReport, styles: PdfStyles) -> Table:
    rows: list[list[object]] = [
        [
            "天",
            "餐次",
            "餐段",
            "菜品",
            "菜系",
            "份数",
            "单份(¥)",
            "过敏原",
        ]
    ]
    for day in sorted(report.menu, key=lambda item: item.day):
        for meal in sorted(day.meals, key=lambda item: _MEAL_ORDER.get(item.meal, 99)):
            for dish in meal.dishes:
                rows.append(
                    [
                        str(day.day),
                        _meal_label(meal.meal),
                        _SLOT_LABELS.get(dish.slot, dish.slot),
                        _p(dish.name, styles.tiny),
                        _CUISINE_LABELS.get(dish.cuisine, dish.cuisine),
                        str(dish.servings),
                        f"{dish.cost_cents_per_serving / 100:.2f}",
                        _p(_allergen_text(dish.allergens), styles.tiny),
                    ]
                )
    return _table(rows, [28, 34, 34, 150, 26, 36, 52, 163])


def _cost_table(report: CanteenReport) -> Table:
    rows: list[list[object]] = [
        ["天", "当日总成本(¥)", "早餐单份(¥)", "午餐单份(¥)", "晚餐单份(¥)"]
    ]
    for day in sorted(report.menu, key=lambda item: item.day):
        meal_costs = {
            meal.meal: meal.cost_cents_per_serving for meal in day.meals
        }
        rows.append(
            [
                str(day.day),
                _money(day.cost_cents),
                *[
                    f"{meal_costs[meal] / 100:.2f}" if meal in meal_costs else "—"
                    for meal in MEALS
                ],
            ]
        )
    return _table(rows, [48, 130, 115, 115, 115], font_size=7.5, leading=9.5)


def _packaging_table(packaging: list[PackagingView], styles: PdfStyles) -> Table:
    rows: list[list[object]] = [
        ["食材", "需求(g)", "包装", "采购(g)", "浪费(g)", "成本(¥)"]
    ]
    for row in sorted(packaging, key=lambda item: (item.name, item.food_id)):
        rows.append(
            [
                _p(row.name, styles.tiny),
                _num(row.required_g),
                f"{row.packs}×{_num(row.pack_size_g)}g",
                _num(row.purchase_g),
                _num(row.waste_g),
                f"{row.cost_cents / 100:.2f}",
            ]
        )
    return _table(rows, [153, 85, 95, 85, 55, 50], font_size=7.2, leading=9.0)


def _standards(report: CanteenReport) -> list[NutritionCheckView]:
    seen: dict[tuple[str, str], NutritionCheckView] = {}
    for check in report.nutrition_checks:
        seen.setdefault((check.meal, check.nutrient), check)
    return sorted(
        seen.values(),
        key=lambda item: (
            _MEAL_ORDER.get(item.meal, 99),
            _NUTRIENT_ORDER.get(item.nutrient, 99),
            item.nutrient,
        ),
    )


def _failure_note(check: NutritionCheckView) -> str:
    if check.min_value is not None and check.actual < check.min_value:
        return f"低于下限 {_num(check.min_value - check.actual)} {check.unit}"
    if check.max_value is not None and check.actual > check.max_value:
        return f"高于上限 {_num(check.actual - check.max_value)} {check.unit}"
    return "未通过"


def _nutrition_tables(report: CanteenReport, styles: PdfStyles) -> list[object]:
    checks = report.nutrition_checks
    passed = sum(1 for check in checks if check.passed)
    failures = sorted(
        (check for check in checks if not check.passed),
        key=lambda item: (
            item.day,
            _MEAL_ORDER.get(item.meal, 99),
            _NUTRIENT_ORDER.get(item.nutrient, 99),
            item.nutrient,
        ),
    )
    story: list[object] = [
        heading(
            (
                f"共 {len(checks)} 项检查，通过 {passed} 项，失败 {len(failures)} 项；"
                f"达标率 {_pct(passed / len(checks) if checks else 0.0)}。"
            ),
            styles.body,
        ),
        Spacer(1, 5),
    ]

    standards = _standards(report)
    if standards:
        story.append(heading("营养标准（每餐每人）", styles.body))
        rows: list[list[object]] = [["餐次", "营养项", "下限", "上限", "单位"]]
        for check in standards:
            rows.append(
                [
                    _meal_label(check.meal),
                    f"{_NUTRIENT_LABELS.get(check.nutrient, check.nutrient)}（{check.nutrient}）",
                    _num(check.min_value) if check.min_value is not None else "—",
                    _num(check.max_value) if check.max_value is not None else "—",
                    check.unit,
                ]
            )
        story.extend([_table(rows, [55, 238, 90, 90, 50], font_size=7.2, leading=9.0), Spacer(1, 7)])

    story.append(heading("逐餐营养与达标（每餐每人）", styles.body))
    by_meal: dict[tuple[int, str], dict[str, NutritionCheckView]] = {}
    for check in checks:
        by_meal.setdefault((check.day, check.meal), {})[check.nutrient] = check
    matrix_rows: list[list[object]] = [
        [
            "天",
            "餐次",
            "能量(kcal)",
            "蛋白质(g)",
            "脂肪(g)",
            "碳水(g)",
            "纤维(g)",
            "钠(mg)",
            "钙(mg)",
            "铁(mg)",
            "维C(mg)",
            "达标",
        ]
    ]
    for day in sorted(report.menu, key=lambda item: item.day):
        for meal in sorted(day.meals, key=lambda item: _MEAL_ORDER.get(item.meal, 99)):
            meal_checks = by_meal.get((day.day, meal.meal), {})
            values = [
                _num(meal_checks[nutrient].actual) if nutrient in meal_checks else "—"
                for nutrient in NUTRIENTS
            ]
            if not meal_checks:
                verdict = "—"
            else:
                ok_count = sum(1 for item in meal_checks.values() if item.passed)
                verdict = f"{ok_count}/{len(meal_checks)}"
            matrix_rows.append([str(day.day), _meal_label(meal.meal), *values, verdict])
    story.append(_table(matrix_rows, [26, 30, 48, 46, 42, 44, 42, 46, 42, 38, 40, 79]))

    story.append(Spacer(1, 7))
    if not failures:
        story.append(heading("未达标明细：全部营养窗口通过，0 项未达标。", styles.body))
        return story
    story.append(heading(f"未达标明细（{len(failures)} 项）", styles.body))
    failure_rows: list[list[object]] = [
        ["天", "餐次", "营养项", "实际", "下限", "上限", "单位", "未达标说明"]
    ]
    for check in failures:
        failure_rows.append(
            [
                str(check.day),
                _meal_label(check.meal),
                f"{_NUTRIENT_LABELS.get(check.nutrient, check.nutrient)}（{check.nutrient}）",
                _num(check.actual),
                _num(check.min_value) if check.min_value is not None else "—",
                _num(check.max_value) if check.max_value is not None else "—",
                check.unit,
                _p(_failure_note(check), styles.tiny),
            ]
        )
    story.append(_table(failure_rows, [30, 40, 105, 62, 55, 55, 42, 134]))
    return story


def _capacity_table(report: CanteenReport) -> Table:
    rows: list[list[object]] = [
        ["天", "餐次", "菜品数", "供餐份数", "产能上限", "工时(分钟)", "可用工时(分钟)"]
    ]
    for item in sorted(
        report.capacity,
        key=lambda row: (row.day, _MEAL_ORDER.get(row.meal, 99)),
    ):
        rows.append(
            [
                str(item.day),
                _meal_label(item.meal),
                str(item.dishes),
                str(item.servings),
                str(item.max_servings),
                str(item.labor_minutes),
                str(item.labor_capacity_minutes),
            ]
        )
    return _table(rows, [40, 40, 55, 85, 85, 105, 113], font_size=7.2, leading=9.0)


def _consistency_table(checks: list[ConsistencyCheckView], styles: PdfStyles) -> Table:
    rows: list[list[object]] = [["检查项", "结果", "详情"]]
    for check in checks:
        rows.append(
            [
                _p(check.name, styles.tiny),
                "通过" if check.passed else "未通过",
                _p(check.detail or "—", styles.tiny),
            ]
        )
    return _table(rows, [175, 45, 303], font_size=7.2, leading=9.0)


def _violations_story(report: CanteenReport, styles: PdfStyles) -> list[object]:
    if not report.violations:
        return [heading("独立校验器违规：0 项。", styles.body)]
    story: list[object] = [
        heading(f"独立校验器违规（{len(report.violations)} 项）", styles.body)
    ]
    rows: list[list[object]] = [["代码", "说明", "天", "餐次", "详情"]]
    for violation in report.violations:
        detail = json.dumps(violation.detail, ensure_ascii=False, sort_keys=True)
        rows.append(
            [
                _p(violation.code, styles.tiny),
                _p(violation.message, styles.tiny),
                str(violation.day) if violation.day is not None else "—",
                _meal_label(violation.meal) if violation.meal is not None else "—",
                _p(detail if violation.detail else "—", styles.tiny),
            ]
        )
    story.append(_table(rows, [105, 225, 38, 42, 113], font_size=7.0, leading=9.0))
    return story


def _owner_story(
    report: CanteenReport,
    summary: ReportSummary,
    styles: PdfStyles,
) -> list[object]:
    story: list[object] = [
        heading(f"食衡 · 食堂 {summary.days} 天菜单报告", styles.title),
        heading(
            (
                f"导出格式 {CANTEEN_REPORT_PDF_SCHEMA_VERSION} · 只读打印版 · "
                "请按 A4 双面打印"
            ),
            styles.subtitle,
        ),
        *_meta_story(report, styles),
        *_adjustments_story(report, styles),
        section_title("报告摘要", styles),
        _summary_table(summary, styles),
        section_title(f"{summary.days} 天菜单", styles),
        heading(
            (
                f"共 {len(report.menu)} 天，{summary.entries} 道次，"
                f"{summary.unique_dishes} 种菜品；份数为该餐该菜供餐份数，"
                "单份成本为该菜每份成本。"
            ),
            styles.body,
        ),
        Spacer(1, 5),
        _menu_table(report, styles),
        section_title("营养报告", styles),
        *_nutrition_tables(report, styles),
        section_title("成本报告", styles),
        heading(
            (
                f"{summary.days} 天总成本 {_money(summary.total_cost_cents)}；"
                f"总预算 {_money(summary.total_budget_cents)}；"
                f"预算使用率 {_pct(summary.budget_utilization)}；"
                f"人均日成本 {_money(summary.per_diner_day_cost_cents)}。"
                "餐次成本为单份成本，当日总成本按全食堂人数计。"
            ),
            styles.body,
        ),
        Spacer(1, 5),
        _cost_table(report),
        section_title("采购包装与浪费", styles),
        heading(
            (
                f"包装项 {summary.packaging_items} 项，共 {summary.packaging_packs} 包，"
                f"包装成本 {_money(summary.packaging_cost_cents)}，"
                f"浪费 {_grams(summary.waste_g)}（{_pct(summary.waste_rate)}）。"
            ),
            styles.body,
        ),
        Spacer(1, 5),
        _packaging_table(report.packaging, styles),
        section_title("产能与工时", styles),
        heading(f"共 {summary.capacity_checks} 项餐次产能/工时检查。", styles.body),
        Spacer(1, 5),
        _capacity_table(report),
        section_title("约束与一致性", styles),
        heading(
            (
                f"求解状态 {report.solver_status}（{_solver_label(report.solver_status)}），"
                f"求解耗时 {report.solve_ms} ms；独立校验器违规 {len(report.violations)} 项；"
                f"报告一致性检查 {_consistency_line(report)}。"
            ),
            styles.body,
        ),
        Spacer(1, 4),
        *_violations_story(report, styles),
        Spacer(1, 4),
    ]
    if report.consistency_checks:
        story.append(_consistency_table(report.consistency_checks, styles))
    else:
        story.append(heading("无一致性检查数据。", styles.body))
    story.append(
        heading(
            (
                "说明：本报告由食衡求解器生成并经独立校验器复算；导出文件为只读打印版，"
                "不构成医疗或营养诊疗建议。"
            ),
            styles.note,
        )
    )
    return story


def _probe_note(probe: dict[str, object]) -> str:
    violations = probe.get("violations")
    if isinstance(violations, list) and violations:
        return "违规：" + ", ".join(str(item) for item in violations)
    if probe.get("result") == "feasible":
        return "放宽后找到可行解"
    return "—"


def _conflict_story(report: CanteenReport, styles: PdfStyles) -> list[object]:
    story: list[object] = [
        heading("食衡 · 食堂菜单报告（无可行菜单）", styles.title),
        heading(
            (
                f"导出格式 {CANTEEN_REPORT_PDF_SCHEMA_VERSION} · 只读打印版 · "
                f"状态：{_status_label(report.status)}"
            ),
            styles.subtitle,
        ),
        *_meta_story(report, styles),
        *_adjustments_story(report, styles),
        section_title("处理结论", styles),
        heading(
            (
                f"本报告状态为「{_status_label(report.status)}」（{report.status}），"
                "未返回菜单、成本与营养快照。为保证约束完整性，本文件不包含任何菜单或营养数字。"
            ),
            styles.body,
        ),
        section_title("违规项", styles),
        *_violations_story(report, styles),
        section_title("冲突诊断", styles),
    ]
    diagnosis = report.conflict_diagnosis
    if diagnosis is None:
        story.append(heading("无冲突诊断数据。", styles.body))
    else:
        groups = (
            "、".join(_conflict_label(group) for group in diagnosis.conflict_groups)
            if diagnosis.conflict_groups
            else "无（单约束放宽不足）"
        )
        story.extend(
            [
                heading(
                    (
                        f"诊断状态：{diagnosis.solver_status}（{_solver_label(diagnosis.solver_status)}）。"
                    ),
                    styles.body,
                ),
                heading(f"诊断结论：{diagnosis.message or '—'}", styles.body),
                heading(f"可恢复可行的单约束放宽组：{groups}", styles.body),
                Spacer(1, 5),
            ]
        )
        probe_rows: list[list[object]] = [
            ["放宽约束", "结果", "求解状态", "耗时(ms)", "说明"]
        ]
        for probe in diagnosis.probes:
            result = str(probe.get("result", "—"))
            result_label = {"feasible": "可解", "infeasible": "不可行"}.get(result, result)
            status = str(probe.get("status", "—"))
            status_text = _solver_label(status) if status in _SOLVER_STATUS_LABELS else status
            wall = probe.get("wall_ms")
            probe_rows.append(
                [
                    _p(_conflict_label(str(probe.get("relax", "—"))), styles.tiny),
                    result_label,
                    status_text,
                    str(wall) if wall is not None else "—",
                    _p(_probe_note(probe), styles.tiny),
                ]
            )
        story.append(_table(probe_rows, [105, 55, 80, 55, 228], font_size=7.2, leading=9.0))
    story.append(section_title("一致性检查", styles))
    if report.consistency_checks:
        story.append(_consistency_table(report.consistency_checks, styles))
    else:
        story.append(heading("无一致性检查数据。", styles.body))
    story.append(
        heading(
            (
                "说明：本报告由食衡求解器生成；不可行/未证明报告不包含可用菜单，"
                "导出文件为只读打印版，不构成医疗或营养诊疗建议。"
            ),
            styles.note,
        )
    )
    return story


def render_canteen_report_pdf(report: CanteenReport) -> bytes:
    """Render a persisted canteen report as a deterministic A4 PDF."""
    styles = PdfStyles()
    if report.status == "ok" and report.summary is not None:
        story = _owner_story(report, report.summary, styles)
        title = f"食衡 食堂 {report.summary.days} 天菜单报告"
    else:
        story = _conflict_story(report, styles)
        title = f"食衡 食堂菜单报告（{_status_label(report.status)}）"
    return build_pdf(
        story,
        title=title,
        footer_label=f"食堂菜单报告 {report.id}",
        subject=CANTEEN_REPORT_PDF_SCHEMA_VERSION,
    )