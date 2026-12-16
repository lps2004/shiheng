"""G17 printable plan PDF export evidence on the built-in fixture.

Runs the real FastAPI app + SQLite and parses returned PDFs with pypdf:
1. Owner PDF contract: 200, application/pdf, safe attachment filename,
   private/no-store + nosniff/noindex headers, A4 pages, metadata.
2. Owner PDF completeness: household/budget/plan id/version/status, 7 day
   labels, every planned recipe name, every grocery name, totals, notes.
3. Owner PDF read-only + reproducible page text (no DB row count changes).
4. Unknown plan owner PDF -> 404 JSON (not a PDF).
5. Replanned plan v2 PDF filename/text contains version 2 and parent plan.
6. OpenAPI lists both PDF export paths; existing plan detail route still works.
7. Shared-link PDF contract: static filename, public security headers, A4 pages,
   metadata; only whitelisted public projection rendered.
8. Shared PDF PII check: forbidden marker strings absent from text; raw plan id,
   share id and bearer token absent from PDF bytes.
9. Revoked + unknown share tokens -> identical 404 JSON bodies.
10. Expired token (injected clock, real service/repo) -> same uniform 404.

Synthetic fixture probe only; not visual print/PDF-A certification or real-user
sharing analytics.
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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pypdf import PdfReader

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.application.export_contracts import PDF_MEDIA_TYPE
from shiheng.application.plan_export import PlanExportService
from shiheng.application.planning_service import PlanningService
from shiheng.application.share_service import PlanShareService
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.share_link_repository import SqlAlchemyShareLinkRepository
from shiheng.shared.errors import NotFoundError

EVAL_VERSION = "p1-plan-pdf-eval-v1"
SCENARIO_FIELDS = ("scenario", "expected", "observed", "passed", "detail")
A4_WIDTH = 595.28
A4_HEIGHT = 841.89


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


def _reader(content: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(content))


def _pages_text(content: bytes) -> list[str]:
    return [page.extract_text() or "" for page in _reader(content).pages]


def _compact(content: bytes) -> str:
    return "".join("".join(_pages_text(content)).split())


def _a4_pages(content: bytes) -> tuple[int, int]:
    reader = _reader(content)
    a4 = sum(
        1
        for page in reader.pages
        if round(float(page.mediabox.width), 2) == A4_WIDTH
        and round(float(page.mediabox.height), 2) == A4_HEIGHT
    )
    return len(reader.pages), a4


class _Clock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


def _sql_counts(db_path: Path) -> tuple[int, int, list[str]]:
    with sqlite3.connect(db_path) as connection:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]
        plans = int(connection.execute("SELECT COUNT(*) FROM plans").fetchone()[0])
        shares = int(
            connection.execute("SELECT COUNT(*) FROM plan_share_links").fetchone()[0]
        )
    return plans, shares, tables


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g17-eval-"))
    db_path = temp_dir / "eval.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        auto_create_tables=True,
        default_time_limit_s=2.0,
        solver_workers=4,
    )
    rows: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    try:
        with TestClient(create_app(settings, embedder=HashingEmbeddingClient())) as client:
            created = client.post(
                "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 2.0}
            )
            assert created.status_code == 201, created.text
            plan: dict[str, Any] = created.json()["plan"]
            plan_id = plan["id"]
            catalog = Catalog.from_dir(default_fixture_dir())
            recipe_names = sorted(
                {
                    catalog.recipe(item["recipe_id"]).name
                    for day in plan["days"]
                    for item in day["items"]
                }
            )
            grocery_names = sorted({item["name"] for item in plan["grocery"]["items"]})

            owner = client.get(f"/api/v1/plans/{plan_id}/export.pdf")
            owner_content = owner.content
            owner_pages, owner_a4 = _a4_pages(owner_content)
            owner_meta = _reader(owner_content).metadata
            headers_ok = (
                owner.headers.get("content-type") == PDF_MEDIA_TYPE
                and owner.headers.get("content-disposition")
                == f'attachment; filename="shiheng-plan-{plan_id}-v1.pdf"'
                and owner.headers.get("cache-control") == "private, no-store"
                and owner.headers.get("pragma") == "no-cache"
                and owner.headers.get("referrer-policy") == "no-referrer"
                and owner.headers.get("x-content-type-options") == "nosniff"
                and owner.headers.get("x-robots-tag") == "noindex, nofollow"
            )
            owner_layout_ok = (
                owner.status_code == 200
                and owner_content.startswith(b"%PDF-")
                and owner_pages >= 2
                and owner_a4 == owner_pages
                and owner_meta is not None
                and owner_meta.title == "食衡 家庭周计划 v1"
                and owner_meta.author == "食衡"
                and owner_meta.subject == "p1-plan-pdf-v1"
            )
            metrics["owner_pdf_pages"] = owner_pages
            rows.append(
                _row(
                    "owner_pdf_contract_a4_headers_metadata",
                    "200 PDF, safe filename/headers, >=2 A4 pages, title/author/subject",
                    (
                        f"status={owner.status_code}; headers_ok={headers_ok}; "
                        f"pages={owner_pages}; a4_pages={owner_a4}; "
                        f"title={owner_meta.title if owner_meta else None}"
                    ),
                    headers_ok and owner_layout_ok,
                )
            )

            owner_compact = _compact(owner_content)
            owner_recipe_hits = sum(name in owner_compact for name in recipe_names)
            owner_grocery_hits = sum(name in owner_compact for name in grocery_names)
            day_hits = sum(f"第{day}天" in owner_compact for day in range(1, 8))
            owner_required = [
                "食衡·家庭周计划",
                "家庭：两口之家（2人）",
                "周预算：¥500.00",
                f"计划编号：{plan_id}",
                "版本：v1",
                "状态：最优解",
                "一周菜单",
                "采购清单",
                "预算内：是",
                f"计划总成本：¥{plan['total_cost_cents'] / 100:.2f}",
                f"采购合计：¥{plan['grocery']['total_cost_cents'] / 100:.2f}",
                "不构成医疗或营养诊疗建议",
            ]
            missing_required = [item for item in owner_required if item not in owner_compact]
            owner_complete = (
                owner_recipe_hits == len(recipe_names)
                and owner_grocery_hits == len(grocery_names)
                and day_hits == 7
                and not missing_required
            )
            metrics["owner_recipe_names_found"] = owner_recipe_hits
            metrics["owner_grocery_items_found"] = owner_grocery_hits
            rows.append(
                _row(
                    "owner_pdf_content_completeness",
                    "household/budget/plan/version/status/7 days/all recipes/grocery/totals/notes",
                    (
                        f"day_labels={day_hits}/7; recipes={owner_recipe_hits}/{len(recipe_names)}; "
                        f"grocery={owner_grocery_hits}/{len(grocery_names)}; "
                        f"missing_required={missing_required}"
                    ),
                    owner_complete,
                )
            )

            before_counts = _sql_counts(db_path)[:2]
            again = client.get(f"/api/v1/plans/{plan_id}/export.pdf")
            after_counts = _sql_counts(db_path)[:2]
            same_text = _pages_text(again.content) == _pages_text(owner_content)
            rows.append(
                _row(
                    "owner_pdf_read_only_and_reproducible_text",
                    "re-export page text identical; plans/share row counts unchanged",
                    (
                        f"same_text={same_text}; before={before_counts}; "
                        f"after={after_counts}"
                    ),
                    again.status_code == 200
                    and same_text
                    and before_counts == after_counts,
                )
            )

            missing_owner = client.get("/api/v1/plans/plan_missing/export.pdf")
            missing_owner_error = missing_owner.json().get("error", {})
            rows.append(
                _row(
                    "owner_pdf_unknown_plan_returns_json_404",
                    "unknown plan -> 404 JSON, not a PDF",
                    (
                        f"status={missing_owner.status_code}; "
                        f"content_type={missing_owner.headers.get('content-type')}; "
                        f"error_code={missing_owner_error.get('code')}; "
                        f"message={missing_owner_error.get('message')}"
                    ),
                    missing_owner.status_code == 404
                    and missing_owner.headers.get("content-type", "").startswith(
                        "application/json"
                    )
                    and not missing_owner.content.startswith(b"%PDF-")
                    and missing_owner_error.get("code") == "NOT_FOUND"
                    and missing_owner_error.get("message") == "unknown plan: plan_missing",
                )
            )

            replanned = client.post(
                f"/api/v1/plans/{plan_id}/replan",
                json={"freeze_days": [1], "time_limit_s": 2.0},
            )
            assert replanned.status_code == 201, replanned.text
            new_plan = replanned.json()["plan"]
            new_id = new_plan["id"]
            replan_pdf = client.get(f"/api/v1/plans/{new_id}/export.pdf")
            replan_compact = _compact(replan_pdf.content)
            replan_ok = (
                replan_pdf.status_code == 200
                and replan_pdf.headers.get("content-disposition")
                == f'attachment; filename="shiheng-plan-{new_id}-v2.pdf"'
                and "版本：v2" in replan_compact
                and f"父计划：{plan_id}" in replan_compact
                and f"计划编号：{new_id}" in replan_compact
            )
            rows.append(
                _row(
                    "replan_v2_pdf_filename_and_parent",
                    "replanned plan exports as v2 with parent plan reference",
                    (
                        f"status={replan_pdf.status_code}; "
                        f"disposition={replan_pdf.headers.get('content-disposition')}; "
                        f"has_v2={'版本：v2' in replan_compact}; "
                        f"has_parent={f'父计划：{plan_id}' in replan_compact}"
                    ),
                    replan_ok,
                )
            )

            openapi = client.get("/openapi.json")
            paths = openapi.json().get("paths", {}) if openapi.status_code == 200 else {}
            plan_get = client.get(f"/api/v1/plans/{new_id}")
            openapi_ok = (
                openapi.status_code == 200
                and "/api/v1/plans/{plan_id}/export.pdf" in paths
                and "/api/v1/shared/plans/{token}/export.pdf" in paths
                and plan_get.status_code == 200
            )
            rows.append(
                _row(
                    "openapi_lists_pdf_routes_and_existing_route_intact",
                    "both export paths in OpenAPI; GET plan detail still 200",
                    (
                        f"openapi={openapi.status_code}; "
                        f"owner_path={'/api/v1/plans/{plan_id}/export.pdf' in paths}; "
                        f"shared_path={'/api/v1/shared/plans/{token}/export.pdf' in paths}; "
                        f"plan_detail={plan_get.status_code}"
                    ),
                    openapi_ok,
                )
            )

            link_response = client.post(
                f"/api/v1/plans/{plan_id}/share-links", json={}
            )
            assert link_response.status_code == 201, link_response.text
            link = link_response.json()
            token = link["token"]
            share_id = link["link"]["id"]
            shared = client.get(f"/api/v1/shared/plans/{token}/export.pdf")
            shared_content = shared.content
            shared_pages, shared_a4 = _a4_pages(shared_content)
            shared_meta = _reader(shared_content).metadata
            shared_headers_ok = (
                shared.status_code == 200
                and shared.headers.get("content-type") == PDF_MEDIA_TYPE
                and shared.headers.get("content-disposition")
                == 'attachment; filename="shiheng-shared-plan.pdf"'
                and shared.headers.get("cache-control") == "no-store"
                and shared.headers.get("pragma") == "no-cache"
                and shared.headers.get("referrer-policy") == "no-referrer"
                and shared.headers.get("x-content-type-options") == "nosniff"
                and shared.headers.get("x-robots-tag") == "noindex, nofollow"
            )
            shared_layout_ok = (
                shared_content.startswith(b"%PDF-")
                and shared_pages >= 2
                and shared_a4 == shared_pages
                and shared_meta is not None
                and shared_meta.title == "食衡 共享家庭周计划 v1"
                and shared_meta.author == "食衡"
                and shared_meta.subject == "p1-plan-pdf-v1"
            )
            metrics["shared_pdf_pages"] = shared_pages
            rows.append(
                _row(
                    "shared_pdf_contract_static_filename_headers_a4",
                    "200 PDF, static filename, public no-store/no-referrer headers, A4 pages",
                    (
                        f"status={shared.status_code}; headers_ok={shared_headers_ok}; "
                        f"pages={shared_pages}; a4_pages={shared_a4}; "
                        f"title={shared_meta.title if shared_meta else None}"
                    ),
                    shared_headers_ok and shared_layout_ok,
                )
            )

            shared_compact = _compact(shared_content)
            shared_text = "\n".join(_pages_text(shared_content))
            shared_forbidden = [
                marker
                for marker in (
                    plan_id,
                    token,
                    share_id,
                    "h1",
                    "两口之家",
                    "丈夫",
                    "妻子",
                    "周预算",
                    "预算",
                    "过敏原",
                    "members",
                    "allergies",
                    "household",
                )
                if marker in shared_text
            ]
            raw_secret_hits = [
                name
                for name, value in (
                    ("plan_id", plan_id),
                    ("share_id", share_id),
                    ("token", token),
                )
                if value.encode() in shared_content
            ]
            shared_content_ok = (
                "食衡·共享家庭周计划" in shared_compact
                and "计划版本：v1" in shared_compact
                and "总成本：" in shared_compact
                and "共享链接到期时间：" in shared_compact
                and all(name in shared_compact for name in recipe_names)
                and all(name in shared_compact for name in grocery_names)
                and "采购合计：¥" in shared_compact
                and "不构成医疗或营养诊疗建议" in shared_compact
            )
            metrics["shared_forbidden_hits"] = len(shared_forbidden) + len(raw_secret_hits)
            rows.append(
                _row(
                    "shared_pdf_public_projection_no_private_fields",
                    "public recipes/grocery/expiry present; 0 private markers/raw secrets",
                    (
                        f"content_ok={shared_content_ok}; "
                        f"forbidden_text_hits={shared_forbidden}; "
                        f"raw_secret_hits={raw_secret_hits}"
                    ),
                    shared_content_ok
                    and not shared_forbidden
                    and not raw_secret_hits,
                )
            )

            revoked = client.delete(f"/api/v1/households/h1/share-links/{share_id}")
            assert revoked.status_code == 200
            gone_pdf = client.get(f"/api/v1/shared/plans/{token}/export.pdf")
            unknown_pdf = client.get(
                "/api/v1/shared/plans/not-a-real-token-xxxxxxxxxxxxxxxx/export.pdf"
            )
            gone_error = gone_pdf.json().get("error", {})
            uniform_404 = (
                gone_pdf.status_code == 404
                and unknown_pdf.status_code == 404
                and gone_pdf.headers.get("content-type", "").startswith(
                    "application/json"
                )
                and gone_pdf.json() == unknown_pdf.json()
                and gone_error.get("code") == "NOT_FOUND"
                and gone_error.get("message") == "share link unavailable"
            )
            rows.append(
                _row(
                    "shared_pdf_revoked_and_unknown_uniform_404",
                    "revoked and unknown tokens return identical 404 JSON bodies",
                    (
                        f"revoked_status={gone_pdf.status_code}; "
                        f"unknown_status={unknown_pdf.status_code}; "
                        f"body_equal={gone_pdf.json() == unknown_pdf.json()}; "
                        f"error_code={gone_error.get('code')}; "
                        f"message={gone_error.get('message')}"
                    ),
                    uniform_404,
                )
            )

            # Expiry path via the real service/repository with an injected clock.
            database = Database(f"sqlite:///{db_path}")
            try:
                eval_catalog = Catalog.from_dir(default_fixture_dir())
                plan_repo = SqlAlchemyPlanRepository(database)
                planning = PlanningService(eval_catalog, plan_repo)
                share_repo = SqlAlchemyShareLinkRepository(database)
                clock = _Clock(datetime(2026, 12, 16, 12, 0, tzinfo=UTC))
                expiring_share = PlanShareService(
                    eval_catalog, plan_repo, share_repo, clock=clock
                )
                expiring_export = PlanExportService(eval_catalog, planning, expiring_share)
                expiring = expiring_share.create(plan_id, expires_in_days=1)
                active_ok = expiring_export.export_shared_plan(
                    expiring.token
                ).content.startswith(b"%PDF-")
                clock.value = clock.value + timedelta(days=1)
                expiry_ok = False
                expiry_message = ""
                try:
                    expiring_export.export_shared_plan(expiring.token)
                except NotFoundError as exc:
                    expiry_ok = True
                    expiry_message = exc.message
                unknown_ok = False
                unknown_message = ""
                try:
                    expiring_export.export_shared_plan(
                        "not-a-real-token-xxxxxxxxxxxxxxxx"
                    )
                except NotFoundError as exc:
                    unknown_ok = True
                    unknown_message = exc.message
                rows.append(
                    _row(
                        "shared_pdf_expired_token_uniform_404",
                        "active exports; at exact expiry and unknown token raise same NotFoundError",
                        (
                            f"active_ok={active_ok}; expiry_raised={expiry_ok}; "
                            f"unknown_raised={unknown_ok}; "
                            f"messages_equal={expiry_message == unknown_message}; "
                            f"message={expiry_message}"
                        ),
                        active_ok
                        and expiry_ok
                        and unknown_ok
                        and expiry_message == unknown_message == "share link unavailable",
                    )
                )
            finally:
                database.dispose()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    passed = sum(1 for row in rows if row["passed"])
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "fixture": (
            "built-in catalog (22 recipes, 3 households), temporary SQLite, "
            "real FastAPI app + pypdf text extraction; h1 household plan"
        ),
        "metrics": {
            "scenarios_total": len(rows),
            "scenarios_passed": passed,
            "all_passed": passed == len(rows),
            "pdf_media_type": PDF_MEDIA_TYPE,
            "owner_pdf_pages": metrics.get("owner_pdf_pages", 0),
            "shared_pdf_pages": metrics.get("shared_pdf_pages", 0),
            "owner_recipe_names_found": metrics.get("owner_recipe_names_found", 0),
            "owner_grocery_items_found": metrics.get("owner_grocery_items_found", 0),
            "shared_forbidden_hits": metrics.get("shared_forbidden_hits"),
            "rejected_unknown_owner_status": 404,
            "rejected_share_status": 404,
        },
        "limitations": [
            "Synthetic fixture probe (built-in 22 recipes / 3 households, one h1 plan); not real-user sharing analytics.",
            "PDF verification is structural/text extraction via pypdf (A4, pages, headers, metadata, text fields); no visual rendering/print raster check, physical printer test, PDF/A archival or accessibility tagging was performed.",
            "Chinese text uses ReportLab built-in STSong-Light CID font (not embedded); rendering depends on viewer CJK font support and was not verified in external desktop/print viewers.",
            "Owner PDF intentionally includes household name and weekly budget for the owner-side export; public token PDF renders only the G15 SharedPlanView whitelist and was checked against fixture PII marker strings and raw secret bytes.",
            "No account/authentication system exists: owner route follows plan_id resource scope; public token remains in URL path, and production access-log redaction/reverse proxy was not verified.",
            "No frontend download button/browser print CSS was added; FR-C-13 canteen menu/cost/nutrition PDF export is still pending.",
        ],
    }
    return summary, rows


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
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g17"))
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
        "command": f"python -m shiheng.evaluation.g17_pdf_eval --out-dir {out_dir.as_posix()}",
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
            "Parses returned PDFs with pypdf; fixture plan ids are random per run, so report hashes change on re-run.",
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