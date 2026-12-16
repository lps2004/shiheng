"""G18 printable canteen report PDF export evidence on the built-in fixture.

Runs the real FastAPI app + SQLite and parses returned PDFs with pypdf:
1. PDF contract: 200 application/pdf, safe filename, private/no-store +
   nosniff/noindex headers, all-A4 pages, metadata.
2. Meta + summary completeness: canteen/report identity, versions, solver
   status/timing, consistency line and all report summary values.
3. Menu completeness: 28 days, every unique dish name, menu headers.
4. Nutrition completeness: 756 checks / 84 meal rows, 9 nutrient standards,
   all-pass marker and no fabricated failure detail.
5. Cost + packaging completeness: cost summary/table headers and every
   packaging item with packs/pack size.
6. Capacity + constraints completeness: 84 capacity checks, every consistency
   check name, zero violations, disclaimer.
7. Read-only + reproducible: repeat export page text equal; DB rows/payload
   unchanged across all prior exports and repeat export.
8. Unknown report -> uniform JSON 404 (not PDF), no DB change.
9. OpenAPI lists export route; existing report/canteen/history routes work.
10. Persisted non-ok report -> conflict-diagnosis PDF with no fabricated
    menu/cost/nutrition numbers.

Synthetic fixture probe only; not visual print/PDF-A certification or
real-canteen analytics.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient
from pypdf import PdfReader

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.application.export_contracts import (
    CANTEEN_REPORT_PDF_SCHEMA_VERSION,
    PDF_MEDIA_TYPE,
)
from shiheng.canteen.models import (
    CanteenReport,
    CanteenViolation,
    ConflictDiagnosis,
)
from shiheng.infrastructure.canteen_report_repository import (
    SqlAlchemyCanteenReportRepository,
)
from shiheng.infrastructure.orm import CanteenReportRow

EVAL_VERSION = "p1-canteen-report-pdf-eval-v1"
SCENARIO_FIELDS = ("scenario", "expected", "observed", "passed", "detail")
A4_WIDTH = 595.28
A4_HEIGHT = 841.89

_NUTRIENT_TOKENS = (
    ("能量", "energy_kcal"),
    ("蛋白质", "protein_g"),
    ("脂肪", "fat_g"),
    ("碳水", "carbs_g"),
    ("膳食纤维", "fiber_g"),
    ("钠", "sodium_mg"),
    ("钙", "calcium_mg"),
    ("铁", "iron_mg"),
    ("维生素 C", "vitamin_c_mg"),
)
_MATRIX_HEADERS = (
    "能量(kcal)",
    "蛋白质(g)",
    "脂肪(g)",
    "碳水(g)",
    "纤维(g)",
    "钠(mg)",
    "钙(mg)",
    "铁(mg)",
    "维C(mg)",
)


def _row(
    scenario: str,
    expected: str,
    observed: str,
    passed: bool,
    detail: str = "",
) -> dict[str, Any]:
    return {
        "scenario": scenario,
        "expected": expected,
        "observed": observed,
        "passed": passed,
        "detail": detail,
    }


def _compact(value: str) -> str:
    return "".join(value.split())


def _money(cents: int) -> str:
    return f"¥{cents / 100:.2f}"


def _pct(rate: float) -> str:
    return f"{rate * 100:.2f}%"


def _num(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def _pages_text(content: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(content))
    return [page.extract_text() or "" for page in reader.pages]


def _a4_pages(content: bytes) -> tuple[int, int]:
    reader = PdfReader(io.BytesIO(content))
    a4 = sum(
        1
        for page in reader.pages
        if round(float(page.mediabox.width), 2) == A4_WIDTH
        and round(float(page.mediabox.height), 2) == A4_HEIGHT
    )
    return len(reader.pages), a4


def _db_state(db_path: Path) -> tuple[int, str]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT id, payload FROM {CanteenReportRow.__tablename__} ORDER BY id"
        ).fetchall()
    digest = hashlib.sha256(
        "\n".join(f"{row[0]}:{row[1]}" for row in rows).encode("utf-8")
    ).hexdigest()
    return len(rows), digest


def _format_time(value: str) -> str:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return f"{parsed.astimezone(UTC):%Y-%m-%d %H:%M} UTC"


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g18-eval-"))
    db_path = temp_dir / "eval.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        auto_create_tables=True,
        default_time_limit_s=5.0,
        solver_workers=4,
    )
    rows: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    try:
        with TestClient(create_app(settings, embedder=HashingEmbeddingClient())) as client:
            created = client.post("/api/v1/canteens/canteen-800/reports")
            assert created.status_code == 202, created.text
            task_id = created.json()["id"]
            task_payload: dict[str, Any] = {}
            for _ in range(240):
                task_resp = client.get(f"/api/v1/canteen-tasks/{task_id}")
                assert task_resp.status_code == 200, task_resp.text
                task_payload = task_resp.json()
                if task_payload["status"] in {"succeeded", "failed", "cancelled"}:
                    break
                time.sleep(0.15)
            assert task_payload.get("status") == "succeeded", task_payload
            report_id = str(task_payload["report_id"])
            report_resp = client.get(f"/api/v1/canteen-reports/{report_id}")
            assert report_resp.status_code == 200, report_resp.text
            report: dict[str, Any] = report_resp.json()
            assert report["status"] == "ok"
            summary: dict[str, Any] = report["summary"]
            state_after_generate = _db_state(db_path)

            pdf_resp = client.get(f"/api/v1/canteen-reports/{report_id}/export.pdf")
            content_type = pdf_resp.headers.get("content-type", "")
            disposition = pdf_resp.headers.get("content-disposition", "")
            expected_filename = f'shiheng-canteen-report-{report_id}.pdf'
            headers_ok = (
                content_type == PDF_MEDIA_TYPE
                and disposition == f'attachment; filename="{expected_filename}"'
                and pdf_resp.headers.get("cache-control") == "private, no-store"
                and pdf_resp.headers.get("pragma") == "no-cache"
                and pdf_resp.headers.get("referrer-policy") == "no-referrer"
                and pdf_resp.headers.get("x-content-type-options") == "nosniff"
                and pdf_resp.headers.get("x-robots-tag") == "noindex, nofollow"
            )
            pages = 0
            a4_pages = 0
            title = ""
            author = ""
            subject = ""
            page_texts: list[str] = []
            if pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF-"):
                pages, a4_pages = _a4_pages(pdf_resp.content)
                reader = PdfReader(io.BytesIO(pdf_resp.content))
                if reader.metadata is not None:
                    title = reader.metadata.title or ""
                    author = reader.metadata.author or ""
                    subject = reader.metadata.subject or ""
                page_texts = [page.extract_text() or "" for page in reader.pages]
            text = "".join("".join(page_texts).split())
            metrics["pdf_pages"] = pages
            metrics["a4_pages"] = a4_pages
            rows.append(
                _row(
                    "canteen_pdf_contract_a4_headers_metadata",
                    "200 application/pdf + safe filename/security headers + all-A4 pages + metadata",
                    (
                        f"status={pdf_resp.status_code}; headers_ok={headers_ok}; "
                        f"pages={pages}; a4_pages={a4_pages}; title={title}"
                    ),
                    pdf_resp.status_code == 200
                    and pdf_resp.content.startswith(b"%PDF-")
                    and headers_ok
                    and pages >= 8
                    and a4_pages == pages
                    and title == "食衡 食堂 28 天菜单报告"
                    and author == "食衡"
                    and subject == CANTEEN_REPORT_PDF_SCHEMA_VERSION,
                )
            )

            checks_meta = report["consistency_checks"]
            passed_checks = sum(1 for check in checks_meta if check["passed"])
            consistency = (
                f"{passed_checks}/{len(checks_meta)}通过"
                f"（{'一致' if report['consistent'] else '不一致'}）"
            )
            meta_tokens = [
                f"食衡·食堂{summary['days']}天菜单报告",
                f"食堂：{_compact(report['canteen_name'])}（{report['canteen_id']}）",
                f"报告编号：{report_id}",
                "状态：通过（ok）",
                f"报告版本：{report['report_version']}",
                f"数据版本：{report['data_version']}",
                f"合成数据：{'是' if report['synthetic'] else '否'}",
                f"求解状态：{report['solver_status']}（最优解）",
                f"求解耗时：{report['solve_ms']}ms",
                f"创建时间：{_compact(_format_time(report['created_at']))}",
                f"目标函数值：{report['objective_millicents']}（millicents）",
                f"独立校验：违规{len(report['violations'])}项",
                f"报告一致性：{consistency}",
            ]
            summary_pairs = [
                f"套餐天数{summary['days']}天",
                f"就餐人数{summary['diner_count']}人",
                f"菜单道次{summary['entries']}道次",
                f"唯一菜品{summary['unique_dishes']}种",
                f"总成本{_money(summary['total_cost_cents'])}",
                f"总预算{_money(summary['total_budget_cents'])}",
                f"预算使用率{_pct(summary['budget_utilization'])}",
                f"人均日成本{_money(summary['per_diner_day_cost_cents'])}",
                f"营养检查{summary['nutrition_checks']}项",
                (
                    f"营养达标{summary['nutrition_passed']}/{summary['nutrition_checks']}"
                    f"（{_pct(summary['nutrition_pass_rate'])}）"
                ),
                f"产能检查{summary['capacity_checks']}项",
                f"包装项数{summary['packaging_items']}项",
                f"包装包数{summary['packaging_packs']}包",
                f"包装成本{_money(summary['packaging_cost_cents'])}",
                f"包装浪费{_num(summary['waste_g'])}g",
                f"浪费率{_pct(summary['waste_rate'])}",
            ]
            missing_meta = [token for token in meta_tokens if token not in text]
            missing_summary = [token for token in summary_pairs if token not in text]
            metrics["summary_pairs_found"] = len(summary_pairs) - len(missing_summary)
            metrics["summary_pairs_total"] = len(summary_pairs)
            rows.append(
                _row(
                    "canteen_pdf_meta_and_summary_complete",
                    "all 17 summary fields (16 pairs) + identity/version/solver/consistency tokens present",
                    (
                        f"meta_found={len(meta_tokens) - len(missing_meta)}/{len(meta_tokens)}; "
                        f"summary_pairs_found={len(summary_pairs) - len(missing_summary)}/"
                        f"{len(summary_pairs)}; missing_meta={missing_meta}; "
                        f"missing_summary={missing_summary}"
                    ),
                    not missing_meta and not missing_summary,
                )
            )

            menu: list[dict[str, Any]] = report["menu"]
            dish_names = sorted(
                {
                    dish["name"]
                    for day in menu
                    for meal in day["meals"]
                    for dish in meal["dishes"]
                }
            )
            missing_dishes = [
                name for name in dish_names if _compact(name) not in text
            ]
            menu_tokens = ["28天菜单", "单份(¥)", "过敏原", "菜系", "份数"]
            missing_menu_tokens = [token for token in menu_tokens if token not in text]
            metrics["owner_dish_names_found"] = len(dish_names) - len(missing_dishes)
            metrics["owner_dish_names_total"] = len(dish_names)
            rows.append(
                _row(
                    "canteen_pdf_menu_complete_all_days_and_dishes",
                    "28 day tables present; every unique dish name and menu header present",
                    (
                        f"days={len(menu)}; entries={summary['entries']}; "
                        f"unique_dishes={len(dish_names)}; "
                        f"missing_dishes={len(missing_dishes)}; "
                        f"missing_menu_tokens={missing_menu_tokens}"
                    ),
                    len(menu) == summary["days"] == 28
                    and not missing_dishes
                    and not missing_menu_tokens,
                )
            )

            nutrition_checks: list[dict[str, Any]] = report["nutrition_checks"]
            nutrition_passed = sum(
                1 for check in nutrition_checks if check["passed"]
            )
            meal_pairs = {
                (check["day"], check["meal"]) for check in nutrition_checks
            }
            nutrient_tokens = [
                _compact(f"{label}（{nutrient}）")
                for label, nutrient in _NUTRIENT_TOKENS
            ]
            nutrition_tokens = [
                "营养报告",
                "营养标准（每餐每人）",
                "逐餐营养与达标（每餐每人）",
                "全部营养窗口通过，0项未达标",
                "未达标明细：",
                *_MATRIX_HEADERS,
            ]
            missing_nutrition = [
                token
                for token in [*nutrient_tokens, *nutrition_tokens]
                if token not in text
            ]
            verdict_count = text.count("9/9")
            actual_tokens = [
                _num(nutrition_checks[0]["actual"]),
                _num(nutrition_checks[-1]["actual"]),
            ]
            missing_actuals = [
                token for token in actual_tokens if token not in text
            ]
            metrics["nutrition_checks"] = len(nutrition_checks)
            metrics["nutrition_meal_pairs"] = len(meal_pairs)
            metrics["nutrition_nutrients_found"] = sum(
                1 for token in nutrient_tokens if token in text
            )
            rows.append(
                _row(
                    "canteen_pdf_nutrition_complete",
                    "756 checks / 84 meal rows / 9 nutrient standards present; 0 failures; 9/9 verdict x84",
                    (
                        f"checks={len(nutrition_checks)}; passed={nutrition_passed}; "
                        f"meal_pairs={len(meal_pairs)}; verdict_9_9={verdict_count}; "
                        f"nutrients_found={metrics['nutrition_nutrients_found']}/9; "
                        f"missing={missing_nutrition}; missing_actuals={missing_actuals}"
                    ),
                    len(nutrition_checks) == 756
                    and nutrition_passed == len(nutrition_checks)
                    and len(meal_pairs) == 84
                    and verdict_count == 84
                    and not missing_nutrition
                    and not missing_actuals,
                )
            )

            packaging: list[dict[str, Any]] = report["packaging"]
            packaging_tokens = [
                "成本报告",
                "当日总成本(¥)",
                "早餐单份(¥)",
                "午餐单份(¥)",
                "晚餐单份(¥)",
                f"{summary['days']}天总成本{_money(summary['total_cost_cents'])}",
                f"总预算{_money(summary['total_budget_cents'])}",
                f"预算使用率{_pct(summary['budget_utilization'])}",
                f"人均日成本{_money(summary['per_diner_day_cost_cents'])}",
                "采购包装与浪费",
                (
                    f"包装项{summary['packaging_items']}项，共{summary['packaging_packs']}包，"
                    f"包装成本{_money(summary['packaging_cost_cents'])}，"
                    f"浪费{_num(summary['waste_g'])}g（{_pct(summary['waste_rate'])}）"
                ),
            ]
            for item in packaging:
                packaging_tokens.append(_compact(item["name"]))
                packaging_tokens.append(
                    f"{item['packs']}×{_num(item['pack_size_g'])}g"
                )
            first_day = min(menu, key=lambda day: day["day"])
            last_day = max(menu, key=lambda day: day["day"])
            packaging_tokens.append(_money(first_day["cost_cents"]))
            packaging_tokens.append(_money(last_day["cost_cents"]))
            missing_packaging = [
                token for token in packaging_tokens if token not in text
            ]
            packaging_names_found = sum(
                1 for item in packaging if _compact(item["name"]) in text
            )
            metrics["owner_packaging_items_found"] = packaging_names_found
            rows.append(
                _row(
                    "canteen_pdf_cost_packaging_complete",
                    "cost summary/day table + every packaging item with packs/pack size",
                    (
                        f"packaging_items={len(packaging)}; names_found={packaging_names_found}; "
                        f"missing_tokens={missing_packaging}"
                    ),
                    len(packaging) == summary["packaging_items"]
                    and packaging_names_found == len(packaging)
                    and not missing_packaging,
                )
            )

            capacity: list[dict[str, Any]] = report["capacity"]
            consistency_names = [
                _compact(check["name"]) for check in checks_meta
            ]
            capacity_tokens = [
                "产能与工时",
                f"共{summary['capacity_checks']}项餐次产能/工时检查",
                "供餐份数",
                "产能上限",
                "工时(分钟)",
                "可用工时(分钟)",
                "约束与一致性",
                "独立校验器违规：0项",
                f"报告一致性检查{consistency}",
                "不构成医疗或营养诊疗建议",
                *consistency_names,
            ]
            missing_capacity = [
                token for token in capacity_tokens if token not in text
            ]
            first_capacity = min(
                capacity, key=lambda row: (row["day"], row["meal"])
            )
            last_capacity = max(
                capacity, key=lambda row: (row["day"], row["meal"])
            )
            capacity_samples = [
                str(first_capacity["max_servings"]),
                str(first_capacity["labor_capacity_minutes"]),
                str(last_capacity["max_servings"]),
                str(last_capacity["labor_capacity_minutes"]),
            ]
            missing_capacity_samples = [
                sample for sample in capacity_samples if sample not in text
            ]
            metrics["capacity_rows"] = len(capacity)
            metrics["consistency_checks_found"] = sum(
                1 for name in consistency_names if name in text
            )
            rows.append(
                _row(
                    "canteen_pdf_capacity_constraints_complete",
                    "84 capacity rows summary + all consistency check names + zero violations + disclaimer",
                    (
                        f"capacity_rows={len(capacity)}; consistency_found="
                        f"{metrics['consistency_checks_found']}/{len(consistency_names)}; "
                        f"missing={missing_capacity}; missing_samples={missing_capacity_samples}"
                    ),
                    len(capacity) == summary["capacity_checks"] == 84
                    and not missing_capacity
                    and not missing_capacity_samples,
                )
            )

            pdf2 = client.get(f"/api/v1/canteen-reports/{report_id}/export.pdf")
            second_pages = (
                [page.extract_text() or "" for page in PdfReader(
                    io.BytesIO(pdf2.content)
                ).pages]
                if pdf2.status_code == 200 and pdf2.content.startswith(b"%PDF-")
                else []
            )
            report_after_resp = client.get(f"/api/v1/canteen-reports/{report_id}")
            state_now = _db_state(db_path)
            same_pages = second_pages == page_texts and bool(page_texts)
            db_unchanged = (
                state_now == state_after_generate
                and state_now == _db_state(db_path)
            )
            report_unchanged = (
                report_after_resp.status_code == 200
                and report_after_resp.json() == report
            )
            metrics["read_only_pages_identical"] = same_pages
            rows.append(
                _row(
                    "canteen_pdf_read_only_and_reproducible",
                    "repeat export page text identical; DB rows/payload unchanged across exports; GET report intact",
                    (
                        f"same_pages={same_pages}; db_unchanged={db_unchanged}; "
                        f"report_unchanged={report_unchanged}; rows={state_now[0]}"
                    ),
                    pdf2.status_code == 200
                    and same_pages
                    and db_unchanged
                    and report_unchanged,
                )
            )

            missing_export = client.get(
                "/api/v1/canteen-reports/creport-missing/export.pdf"
            )
            missing_detail = client.get("/api/v1/canteen-reports/creport-missing")
            body = missing_export.json()
            state_after_missing = _db_state(db_path)
            expected_error = "unknown canteen report: creport-missing"
            rows.append(
                _row(
                    "canteen_pdf_unknown_report_returns_json_404",
                    "unknown report -> 404 JSON NOT_FOUND (not PDF), same body as report detail, no DB change",
                    (
                        f"status={missing_export.status_code}; "
                        f"content_type={missing_export.headers.get('content-type')}; "
                        f"code={body.get('error', {}).get('code')}; "
                        f"message={body.get('error', {}).get('message')}; "
                        f"same_body={body == missing_detail.json()}; "
                        f"db_unchanged={state_after_missing == state_now}"
                    ),
                    missing_export.status_code == 404
                    and missing_export.headers.get("content-type")
                    == "application/json"
                    and body == missing_detail.json()
                    and body.get("error", {}).get("code") == "NOT_FOUND"
                    and body.get("error", {}).get("message") == expected_error
                    and state_after_missing == state_now,
                )
            )

            openapi_resp = client.get("/openapi.json")
            paths = openapi_resp.json().get("paths", {}) if openapi_resp.status_code == 200 else {}
            export_path = "/api/v1/canteen-reports/{report_id}/export.pdf"
            report_path = "/api/v1/canteen-reports/{report_id}"
            export_content = (
                paths.get(export_path, {})
                .get("get", {})
                .get("responses", {})
                .get("200", {})
                .get("content", {})
            )
            detail_resp = client.get(f"/api/v1/canteen-reports/{report_id}")
            canteen_resp = client.get("/api/v1/canteens/canteen-800")
            history_resp = client.get("/api/v1/canteens/canteen-800/reports")
            history_ids = (
                [item["id"] for item in history_resp.json()]
                if history_resp.status_code == 200
                else []
            )
            rows.append(
                _row(
                    "canteen_pdf_openapi_and_existing_routes",
                    "OpenAPI lists export route; existing report/canteen/history routes intact",
                    (
                        f"openapi={openapi_resp.status_code}; export_in_openapi={export_path in paths}; "
                        f"report_in_openapi={report_path in paths}; pdf_content="
                        f"{PDF_MEDIA_TYPE in export_content}; detail={detail_resp.status_code}; "
                        f"canteen={canteen_resp.status_code}; history={history_resp.status_code}; "
                        f"report_in_history={report_id in history_ids}"
                    ),
                    openapi_resp.status_code == 200
                    and export_path in paths
                    and report_path in paths
                    and PDF_MEDIA_TYPE in export_content
                    and detail_resp.status_code == 200
                    and canteen_resp.status_code == 200
                    and history_resp.status_code == 200
                    and report_id in history_ids,
                )
            )

            infeasible_id = "creport-conflict-eval"
            infeasible = CanteenReport(
                id=infeasible_id,
                canteen_id=report["canteen_id"],
                canteen_name=report["canteen_name"],
                status="infeasible",
                created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
                report_version=report["report_version"],
                data_version=report["data_version"],
                synthetic=report["synthetic"],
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
            state: Any = cast(Any, client.app).state.api_state
            SqlAlchemyCanteenReportRepository(state.database).add(infeasible)
            conflict_before = _db_state(db_path)
            conflict_resp = client.get(
                f"/api/v1/canteen-reports/{infeasible_id}/export.pdf"
            )
            conflict_after = _db_state(db_path)
            conflict_json = client.get(f"/api/v1/canteen-reports/{infeasible_id}")
            conflict_title = ""
            conflict_text = ""
            if conflict_resp.status_code == 200 and conflict_resp.content.startswith(
                b"%PDF-"
            ):
                conflict_reader = PdfReader(io.BytesIO(conflict_resp.content))
                if conflict_reader.metadata is not None:
                    conflict_title = conflict_reader.metadata.title or ""
                conflict_text = "".join(
                    "".join(
                        page.extract_text() or "" for page in conflict_reader.pages
                    ).split()
                )
            required_conflict = [
                "食衡·食堂菜单报告（无可行菜单）",
                f"报告编号：{infeasible_id}",
                "状态：已证明无解（infeasible）",
                "未返回菜单、成本与营养快照",
                "HARD_CONSTRAINTS_INFEASIBLE",
                "预算与营养不可同时满足",
                "预算（cost）",
                "放宽「预算」后可解",
                "无一致性检查数据",
                "不构成医疗或营养诊疗建议",
            ]
            forbidden_conflict = [
                "报告摘要",
                "28天菜单",
                "菜单道次",
                "总成本",
                "营养达标",
                "¥",
            ]
            missing_conflict = [
                token for token in required_conflict if token not in conflict_text
            ]
            forbidden_hits = [
                token for token in forbidden_conflict if token in conflict_text
            ]
            metrics["infeasible_forbidden_hits"] = len(forbidden_hits)
            rows.append(
                _row(
                    "canteen_pdf_infeasible_report_no_fabricated_menu",
                    "persisted non-ok report exports conflict diagnosis; no menu/cost/nutrition numbers; read-only",
                    (
                        f"status={conflict_resp.status_code}; title={conflict_title}; "
                        f"missing={missing_conflict}; forbidden_hits={forbidden_hits}; "
                        f"json_status={conflict_json.status_code}; "
                        f"db_unchanged={conflict_before == conflict_after}"
                    ),
                    conflict_resp.status_code == 200
                    and conflict_resp.headers.get("content-type") == PDF_MEDIA_TYPE
                    and conflict_title == "食衡 食堂菜单报告（已证明无解）"
                    and not missing_conflict
                    and not forbidden_hits
                    and conflict_json.status_code == 200
                    and conflict_json.json().get("status") == "infeasible"
                    and conflict_before == conflict_after,
                )
            )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    passed = sum(1 for row in rows if row["passed"])
    summary_doc = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "fixture": (
            "built-in canteen fixture (canteen-800, 60 dishes), temporary SQLite, "
            "real FastAPI app + pypdf text extraction; one solved 28-day report"
        ),
        "metrics": {
            "scenarios_total": len(rows),
            "scenarios_passed": passed,
            "all_passed": passed == len(rows),
            "pdf_media_type": PDF_MEDIA_TYPE,
            "pdf_pages": metrics.get("pdf_pages", 0),
            "a4_pages": metrics.get("a4_pages", 0),
            "summary_pairs_found": metrics.get("summary_pairs_found", 0),
            "summary_pairs_total": metrics.get("summary_pairs_total", 0),
            "owner_dish_names_found": metrics.get("owner_dish_names_found", 0),
            "owner_dish_names_total": metrics.get("owner_dish_names_total", 0),
            "nutrition_checks": metrics.get("nutrition_checks", 0),
            "nutrition_meal_pairs": metrics.get("nutrition_meal_pairs", 0),
            "nutrition_nutrients_found": metrics.get("nutrition_nutrients_found", 0),
            "owner_packaging_items_found": metrics.get("owner_packaging_items_found", 0),
            "capacity_rows": metrics.get("capacity_rows", 0),
            "consistency_checks_found": metrics.get("consistency_checks_found", 0),
            "read_only_pages_identical": metrics.get("read_only_pages_identical"),
            "infeasible_forbidden_hits": metrics.get("infeasible_forbidden_hits"),
            "rejected_unknown_report_status": 404,
        },
        "limitations": [
            "Synthetic fixture probe (built-in canteen-800 fixture, one solved 28-day menu); not real canteen operations or user analytics.",
            "PDF verification is structural/text extraction via pypdf (A4, pages, headers, metadata, field tokens); no visual rendering/print raster check, physical printer test, PDF/A archival or accessibility tagging was performed.",
            "Chinese text uses ReportLab built-in STSong-Light CID font (not embedded); rendering depends on viewer CJK font support and was not verified in external desktop/print viewers.",
            "The infeasible-report PDF scenario uses a persisted synthetic conflict report; solver-generated conflict diagnosis is covered by G7 report tests, not re-solved here. The PDF never fabricates menu/cost/nutrition numbers for non-ok reports.",
            "No account/authentication system exists: canteen export follows report_id resource scope and includes canteen report identifiers; production access-log redaction/reverse proxy was not verified.",
            "No frontend download button/browser print CSS was added; FR-C-11 publish/lock/clone remains out of scope.",
        ],
    }
    return summary_doc, rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SCENARIO_FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in SCENARIO_FIELDS})


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g18"))
    args = parser.parse_args(argv)

    summary, rows = run_evaluation()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    cases_path = out_dir / "scenarios.csv"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _write_csv(cases_path, rows)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "command": f"python -m shiheng.evaluation.g18_canteen_pdf_eval --out-dir {out_dir.as_posix()}",
        "files": {
            summary_path.name: {
                "sha256": _sha256(summary_path),
                "bytes": summary_path.stat().st_size,
            },
            cases_path.name: {
                "sha256": _sha256(cases_path),
                "bytes": cases_path.stat().st_size,
            },
        },
        "notes": [
            "Deterministic local fixture probe: no LLM calls; embedder is HashingEmbeddingClient.",
            "Parses returned PDFs with pypdf; canteen report ids are random per run, so report hashes change on re-run.",
            "summary.json and scenarios.csv are the evidence; manifest records their hashes.",
        ],
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())