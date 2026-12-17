"""G20 canteen report publish/lock/clone evidence on the built-in fixture.

Runs the real FastAPI app + SQLite and inspects API responses, persisted rows
and exported PDFs parsed with pypdf:
1. Baseline generation is an unlocked draft with no publication metadata.
2. Publishing locks the consistent ok report once with a trimmed note and UTC time.
3. Draft PDF shows the draft publication line; locked PDF shows publication status/time/note.
4. Duplicate publish and recalculation of a locked report are rejected with no side effects.
5. Cloning a locked report creates a new unlocked v2 without touching the source.
6. Recalculating the clone creates a v3 ok report with a 360000.00 budget.
7. A second clone from the same locked base is an independent v2 branch.
8. Rejected release paths leave persisted rows and history unchanged.
9. Clone PDF stays draft; publishing the clone does not change the locked base.
10. OpenAPI and history expose publish/clone routes, publication fields and lineage.

Synthetic fixture probe only; not real canteen operations or user analytics.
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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient
from pypdf import PdfReader

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.infrastructure.orm import CanteenReportRow

EVAL_VERSION = "p1-canteen-release-eval-v1"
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


def _wait_task(client: TestClient, task_id: str) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for _ in range(300):
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        payload = cast(dict[str, Any], response.json())
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {payload}")


def _recalculate(
    client: TestClient,
    report_id: str,
    payload: dict[str, Any],
) -> tuple[Any, dict[str, Any], dict[str, Any] | None]:
    response = client.post(
        f"/api/v1/canteen-reports/{report_id}/recalculate",
        json=payload,
    )
    if response.status_code != 202:
        return response, {}, None
    task = _wait_task(client, response.json()["id"])
    report: dict[str, Any] | None = None
    if task.get("status") == "succeeded" and task.get("report_id"):
        report_resp = client.get(f"/api/v1/canteen-reports/{task['report_id']}")
        if report_resp.status_code == 200:
            report = cast(dict[str, Any], report_resp.json())
    return response, task, report


def _pdf_info(content: bytes) -> tuple[int, int, str, str, list[str]]:
    reader = PdfReader(io.BytesIO(content))
    pages = len(reader.pages)
    a4 = sum(
        1
        for page in reader.pages
        if round(float(page.mediabox.width), 2) == A4_WIDTH
        and round(float(page.mediabox.height), 2) == A4_HEIGHT
    )
    title = reader.metadata.title if reader.metadata is not None else ""
    page_texts = [page.extract_text() or "" for page in reader.pages]
    text = "".join("".join(page_texts).split())
    return pages, a4, title or "", text, page_texts


def _payload(db_path: Path, report_id: str) -> str:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            f"SELECT payload FROM {CanteenReportRow.__tablename__} WHERE id = ?",
            (report_id,),
        ).fetchone()
    assert row is not None
    return str(row[0])


def _db_state(db_path: Path) -> tuple[int, str]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT id, payload, published_at, publication_note "
            f"FROM {CanteenReportRow.__tablename__} ORDER BY id"
        ).fetchall()
    digest = hashlib.sha256(
        "\n".join(f"{row[0]}:{row[1]}:{row[2]}:{row[3]}" for row in rows).encode(
            "utf-8"
        )
    ).hexdigest()
    return len(rows), digest


def _is_utc(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.tzinfo is not None and parsed.utcoffset() == timedelta(0)


def _error_code(response: Any) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("code", ""))
    return ""


def _error_message(response: Any) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("message", ""))
    return ""


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g20-eval-"))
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
            generate_task = _wait_task(client, created.json()["id"])
            assert generate_task.get("status") == "succeeded", generate_task
            base_resp = client.get(
                f"/api/v1/canteen-reports/{generate_task['report_id']}"
            )
            assert base_resp.status_code == 200, base_resp.text
            base = base_resp.json()
            base_id = str(base["id"])
            base_payload_before = _payload(db_path, base_id)
            draft_pdf_resp = client.get(f"/api/v1/canteen-reports/{base_id}/export.pdf")
            assert draft_pdf_resp.status_code == 200, draft_pdf_resp.text
            draft_pages, draft_a4, draft_title, draft_text, _ = _pdf_info(
                draft_pdf_resp.content
            )
            metrics["baseline_version"] = base["version"]
            rows.append(
                _row(
                    "baseline_unlocked_draft_snapshot",
                    (
                        "generate succeeds; v1 parent None adjustments 0; ok+consistent; "
                        "locked false, published_at null, publication_note null; "
                        "summary budget 38000000 and parameters 380000.00"
                    ),
                    (
                        f"task={generate_task.get('kind')}/{generate_task.get('status')}; "
                        f"version={base['version']}; parent={base['parent_report_id']}; "
                        f"adjustments={len(base['adjustments'])}; status={base['status']}; "
                        f"consistent={base['consistent']}; locked={base['locked']}; "
                        f"published_at={base['published_at']}; note={base['publication_note']}; "
                        f"budget={base['summary']['total_budget_cents']}; "
                        f"param_budget={base['parameters']['total_budget_cny']}"
                    ),
                    generate_task.get("kind") == "generate"
                    and generate_task.get("status") == "succeeded"
                    and base["version"] == 1
                    and base["parent_report_id"] is None
                    and base["adjustments"] == []
                    and base["status"] == "ok"
                    and base["consistent"] is True
                    and base["locked"] is False
                    and base["published_at"] is None
                    and base["publication_note"] is None
                    and base["summary"]["total_budget_cents"] == 38_000_000
                    and base["parameters"]["total_budget_cny"] == "380000.00",
                )
            )

            _, infeasible_task, infeasible = _recalculate(
                client,
                base_id,
                {"budget": {"total_budget_cny": "1.00"}},
            )
            assert infeasible is not None, infeasible_task
            infeasible_id = str(infeasible["id"])
            assert infeasible["status"] == "infeasible"

            publish_resp = client.post(
                f"/api/v1/canteen-reports/{base_id}/publish",
                json={"note": " 复核<通过> & 归档 "},
            )
            published_base = publish_resp.json()
            base_payload_after_publish = _payload(db_path, base_id)
            with sqlite3.connect(db_path) as connection:
                raw_publication = connection.execute(
                    "SELECT published_at, publication_note FROM canteen_reports "
                    "WHERE id = ?",
                    (base_id,),
                ).fetchone()
            history_after_publish = client.get(
                "/api/v1/canteens/canteen-800/reports"
            ).json()
            history_base = next(
                item for item in history_after_publish if item["id"] == base_id
            )
            base_after_publish = client.get(
                f"/api/v1/canteen-reports/{base_id}"
            ).json()
            metrics["published_note"] = published_base.get("publication_note")
            rows.append(
                _row(
                    "publish_locks_report_once_and_keeps_payload_bytes",
                    (
                        "POST publish 200 -> locked true, UTC published_at, trimmed note; "
                        "report/GET/history agree; persisted columns set; payload unchanged"
                    ),
                    (
                        f"publish={publish_resp.status_code}; locked={published_base.get('locked')}; "
                        f"utc={_is_utc(published_base.get('published_at'))}; "
                        f"note={published_base.get('publication_note')}; "
                        f"status={published_base.get('status')}; "
                        f"payload_unchanged={base_payload_after_publish == base_payload_before}; "
                        f"raw_note={raw_publication[1] if raw_publication else None}; "
                        f"raw_published={raw_publication[0] is not None if raw_publication else False}; "
                        f"get_agrees={base_after_publish == published_base}; "
                        f"history_locked={history_base.get('locked')}; "
                        f"history_note={history_base.get('publication_note')}"
                    ),
                    publish_resp.status_code == 200
                    and published_base.get("locked") is True
                    and _is_utc(published_base.get("published_at"))
                    and published_base.get("publication_note") == "复核<通过> & 归档"
                    and published_base.get("status") == "ok"
                    and base_payload_after_publish == base_payload_before
                    and raw_publication is not None
                    and raw_publication[0] is not None
                    and raw_publication[1] == "复核<通过> & 归档"
                    and base_after_publish == published_base
                    and history_base.get("locked") is True
                    and history_base.get("publication_note") == "复核<通过> & 归档"
                    and history_base.get("published_at") == published_base.get("published_at"),
                )
            )

            locked_pdf_resp = client.get(f"/api/v1/canteen-reports/{base_id}/export.pdf")
            locked_pdf_repeat = client.get(
                f"/api/v1/canteen-reports/{base_id}/export.pdf"
            )
            assert locked_pdf_resp.status_code == 200, locked_pdf_resp.text
            assert locked_pdf_repeat.status_code == 200, locked_pdf_repeat.text
            locked_pages, locked_a4, locked_title, locked_text, locked_page_texts = (
                _pdf_info(locked_pdf_resp.content)
            )
            _, _, _, _, repeat_page_texts = _pdf_info(locked_pdf_repeat.content)
            metrics["pdf_draft_pages"] = draft_pages
            metrics["pdf_locked_pages"] = locked_pages
            rows.append(
                _row(
                    "pdf_shows_draft_then_locked_publication_metadata",
                    (
                        "draft PDF all A4 with 未发布（草稿）, no 已发布并锁定; locked PDF "
                        "all A4 with 已发布并锁定/发布时间/发布备注 and escaped note; "
                        "repeated export page texts identical"
                    ),
                    (
                        f"draft_status={draft_pdf_resp.status_code}; pages={draft_pages}; "
                        f"a4={draft_a4}; title={draft_title}; "
                        f"draft_has_draft={'发布状态：未发布（草稿）' in draft_text}; "
                        f"draft_has_locked={'已发布并锁定' in draft_text}; "
                        f"locked_status={locked_pdf_resp.status_code}; pages={locked_pages}; "
                        f"a4={locked_a4}; title={locked_title}; "
                        f"locked_has_status={'发布状态：已发布并锁定' in locked_text}; "
                        f"locked_has_time={'发布时间：' in locked_text}; "
                        f"locked_has_note={'发布备注：复核<通过>&归档' in locked_text}; "
                        f"repeatable={locked_page_texts == repeat_page_texts}"
                    ),
                    draft_pdf_resp.status_code == 200
                    and draft_pages > 0
                    and draft_a4 == draft_pages
                    and "发布状态：未发布（草稿）" in draft_text
                    and "已发布并锁定" not in draft_text
                    and locked_pdf_resp.status_code == 200
                    and locked_pages > 0
                    and locked_a4 == locked_pages
                    and "发布状态：已发布并锁定" in locked_text
                    and "发布时间：" in locked_text
                    and "发布备注：复核<通过>&归档" in locked_text
                    and "未发布（草稿）" not in locked_text
                    and locked_page_texts == repeat_page_texts,
                )
            )

            state_before_locked = _db_state(db_path)
            history_before_locked = client.get(
                "/api/v1/canteens/canteen-800/reports"
            ).json()
            duplicate_publish = client.post(
                f"/api/v1/canteen-reports/{base_id}/publish",
                json={"note": "二次发布"},
            )
            locked_recalc = client.post(
                f"/api/v1/canteen-reports/{base_id}/recalculate",
                json={"budget": {"total_budget_cny": "360000.00"}},
            )
            base_after_rejected_lock = client.get(
                f"/api/v1/canteen-reports/{base_id}"
            ).json()
            rows.append(
                _row(
                    "locked_report_rejects_duplicate_publish_and_recalculation",
                    (
                        "duplicate publish 422 VALIDATION_ERROR already locked; locked "
                        "recalculate 422 VALIDATION_ERROR; timestamp/history/db unchanged"
                    ),
                    (
                        f"duplicate={duplicate_publish.status_code}/"
                        f"{_error_code(duplicate_publish)}/"
                        f"{_error_message(duplicate_publish)}; "
                        f"recalc={locked_recalc.status_code}/"
                        f"{_error_code(locked_recalc)}/"
                        f"{_error_message(locked_recalc)}; "
                        f"published_at_unchanged="
                        f"{base_after_rejected_lock.get('published_at') == published_base.get('published_at')}; "
                        f"history_same={client.get('/api/v1/canteens/canteen-800/reports').json() == history_before_locked}; "
                        f"db_same={_db_state(db_path) == state_before_locked}"
                    ),
                    duplicate_publish.status_code == 422
                    and _error_code(duplicate_publish) == "VALIDATION_ERROR"
                    and "already locked" in _error_message(duplicate_publish)
                    and locked_recalc.status_code == 422
                    and _error_code(locked_recalc) == "VALIDATION_ERROR"
                    and "locked and cannot be recalculated"
                    in _error_message(locked_recalc)
                    and base_after_rejected_lock.get("published_at")
                    == published_base.get("published_at")
                    and base_after_rejected_lock == published_base
                    and client.get("/api/v1/canteens/canteen-800/reports").json()
                    == history_before_locked
                    and _db_state(db_path) == state_before_locked,
                )
            )

            clone_resp = client.post(f"/api/v1/canteen-reports/{base_id}/clone")
            clone_one = clone_resp.json()
            clone_one_id = str(clone_one["id"])
            base_after_clone = client.get(
                f"/api/v1/canteen-reports/{base_id}"
            ).json()
            rows.append(
                _row(
                    "clone_locked_report_creates_unlocked_v2_copy",
                    (
                        "POST clone 201 -> new id, v2, parent=base, unlocked draft, "
                        "adjustments empty; menu/summary/parameters copied; source unchanged"
                    ),
                    (
                        f"clone={clone_resp.status_code}; new_id={clone_one_id != base_id}; "
                        f"prefix_ok={clone_one_id.startswith('creport-')}; "
                        f"version={clone_one['version']}; parent={clone_one['parent_report_id'] == base_id}; "
                        f"locked={clone_one['locked']}; published_at={clone_one['published_at']}; "
                        f"note={clone_one['publication_note']}; "
                        f"adjustments={clone_one['adjustments']}; "
                        f"menu_same={clone_one['menu'] == published_base['menu']}; "
                        f"summary_same={clone_one['summary'] == published_base['summary']}; "
                        f"parameters_same={clone_one['parameters'] == published_base['parameters']}; "
                        f"base_unchanged={base_after_clone == published_base}; "
                        f"base_payload_same={_payload(db_path, base_id) == base_payload_before}"
                    ),
                    clone_resp.status_code == 201
                    and clone_one_id != base_id
                    and clone_one_id.startswith("creport-")
                    and clone_one["version"] == 2
                    and clone_one["parent_report_id"] == base_id
                    and clone_one["locked"] is False
                    and clone_one["published_at"] is None
                    and clone_one["publication_note"] is None
                    and clone_one["adjustments"] == []
                    and clone_one["status"] == base["status"]
                    and clone_one["consistent"] is True
                    and clone_one["menu"] == published_base["menu"]
                    and clone_one["summary"] == published_base["summary"]
                    and clone_one["parameters"] == published_base["parameters"]
                    and base_after_clone == published_base
                    and _payload(db_path, base_id) == base_payload_before,
                )
            )

            chain_resp, chain_task, chain_report = _recalculate(
                client,
                clone_one_id,
                {"budget": {"total_budget_cny": "360000.00"}},
            )
            assert chain_report is not None, chain_task
            chain_id = str(chain_report["id"])
            base_after_chain = client.get(
                f"/api/v1/canteen-reports/{base_id}"
            ).json()
            metrics["chain_version"] = chain_report["version"]
            metrics["chain_budget_cents"] = chain_report["summary"]["total_budget_cents"]
            metrics["base_budget_cents"] = base_after_chain["summary"][
                "total_budget_cents"
            ]
            rows.append(
                _row(
                    "recalculate_from_clone_creates_v3_ok_and_keeps_locked_base",
                    (
                        "POST recalc clone 202 -> v3 ok/consistent, parent=clone, unlocked; "
                        "budget 36000000; locked base still 38000000 and byte-identical"
                    ),
                    (
                        f"recalc={chain_resp.status_code}; task={chain_task.get('kind')}/"
                        f"{chain_task.get('status')}; version={chain_report['version']}; "
                        f"parent={chain_report['parent_report_id'] == clone_one_id}; "
                        f"status={chain_report['status']}; consistent={chain_report['consistent']}; "
                        f"locked={chain_report['locked']}; "
                        f"adjustments={[item['kind'] for item in chain_report['adjustments']]}; "
                        f"budget={chain_report['summary']['total_budget_cents']}; "
                        f"base_locked={base_after_chain['locked']}; "
                        f"base_budget={base_after_chain['summary']['total_budget_cents']}; "
                        f"base_unchanged={base_after_chain == published_base}; "
                        f"base_payload_same={_payload(db_path, base_id) == base_payload_before}"
                    ),
                    chain_resp.status_code == 202
                    and chain_task.get("status") == "succeeded"
                    and chain_task.get("kind") == "recalculate"
                    and chain_task.get("source_report_id") == clone_one_id
                    and chain_report["version"] == 3
                    and chain_report["parent_report_id"] == clone_one_id
                    and chain_report["status"] == "ok"
                    and chain_report["consistent"] is True
                    and chain_report["locked"] is False
                    and [item["kind"] for item in chain_report["adjustments"]] == ["budget"]
                    and chain_report["summary"]["total_budget_cents"] == 36_000_000
                    and base_after_chain == published_base
                    and base_after_chain["summary"]["total_budget_cents"] == 38_000_000
                    and _payload(db_path, base_id) == base_payload_before,
                )
            )

            sibling_resp = client.post(f"/api/v1/canteen-reports/{base_id}/clone")
            sibling = sibling_resp.json()
            sibling_id = str(sibling["id"])
            clone_one_still = client.get(
                f"/api/v1/canteen-reports/{clone_one_id}"
            ).json()
            base_after_sibling = client.get(
                f"/api/v1/canteen-reports/{base_id}"
            ).json()
            rows.append(
                _row(
                    "second_clone_is_independent_v2_sibling_branch",
                    (
                        "second clone 201 -> distinct v2 id, same parent=locked base, "
                        "unlocked draft, copied content; first clone and base unchanged"
                    ),
                    (
                        f"clone={sibling_resp.status_code}; distinct_id={sibling_id not in {base_id, clone_one_id}}; "
                        f"version={sibling['version']}; parent={sibling['parent_report_id'] == base_id}; "
                        f"locked={sibling['locked']}; adjustments={sibling['adjustments']}; "
                        f"menu_same={sibling['menu'] == published_base['menu']}; "
                        f"summary_same={sibling['summary'] == published_base['summary']}; "
                        f"parameters_same={sibling['parameters'] == published_base['parameters']}; "
                        f"clone_one_unchanged={clone_one_still == clone_one}; "
                        f"base_unchanged={base_after_sibling == published_base}; "
                        f"base_payload_same={_payload(db_path, base_id) == base_payload_before}"
                    ),
                    sibling_resp.status_code == 201
                    and sibling_id not in {base_id, clone_one_id, chain_id}
                    and sibling["version"] == 2
                    and sibling["parent_report_id"] == base_id
                    and sibling["locked"] is False
                    and sibling["published_at"] is None
                    and sibling["publication_note"] is None
                    and sibling["adjustments"] == []
                    and sibling["menu"] == published_base["menu"]
                    and sibling["summary"] == published_base["summary"]
                    and sibling["parameters"] == published_base["parameters"]
                    and clone_one_still == clone_one
                    and base_after_sibling == published_base
                    and _payload(db_path, base_id) == base_payload_before,
                )
            )

            state_before_reject = _db_state(db_path)
            history_before_reject = client.get(
                "/api/v1/canteens/canteen-800/reports"
            ).json()
            infeasible_before = client.get(
                f"/api/v1/canteen-reports/{infeasible_id}"
            ).json()
            missing_publish = client.post(
                "/api/v1/canteen-reports/creport-missing/publish",
                json={"note": "x"},
            )
            missing_clone = client.post(
                "/api/v1/canteen-reports/creport-missing/clone"
            )
            invalid_extra = client.post(
                f"/api/v1/canteen-reports/{base_id}/publish",
                json={"note": "ok", "extra": 1},
            )
            overlong_note = client.post(
                f"/api/v1/canteen-reports/{base_id}/publish",
                json={"note": "备" * 201},
            )
            infeasible_publish = client.post(
                f"/api/v1/canteen-reports/{infeasible_id}/publish",
                json={"note": "x"},
            )
            infeasible_clone = client.post(
                f"/api/v1/canteen-reports/{infeasible_id}/clone"
            )
            rejected_recalc = client.post(
                f"/api/v1/canteen-reports/{base_id}/recalculate",
                json={"budget": {"total_budget_cny": "360000.00"}},
            )
            duplicate_again = client.post(
                f"/api/v1/canteen-reports/{base_id}/publish",
                json={"note": "again"},
            )
            rejection_statuses = [
                missing_publish.status_code,
                missing_clone.status_code,
                invalid_extra.status_code,
                overlong_note.status_code,
                infeasible_publish.status_code,
                infeasible_clone.status_code,
                rejected_recalc.status_code,
                duplicate_again.status_code,
            ]
            rejection_ok = (
                rejection_statuses == [404, 404, 422, 422, 422, 422, 422, 422]
                and _error_code(missing_publish) == "NOT_FOUND"
                and _error_code(missing_clone) == "NOT_FOUND"
                and _error_code(infeasible_publish) == "VALIDATION_ERROR"
                and "can be published" in _error_message(infeasible_publish)
                and _error_code(infeasible_clone) == "VALIDATION_ERROR"
                and "can be cloned" in _error_message(infeasible_clone)
                and _error_code(rejected_recalc) == "VALIDATION_ERROR"
                and "locked and cannot be recalculated"
                in _error_message(rejected_recalc)
                and _error_code(duplicate_again) == "VALIDATION_ERROR"
                and "already locked" in _error_message(duplicate_again)
            )
            state_after_reject = _db_state(db_path)
            history_after_reject = client.get(
                "/api/v1/canteens/canteen-800/reports"
            ).json()
            metrics["rejected_count"] = len(rejection_statuses)
            rows.append(
                _row(
                    "release_rejections_leave_no_state_or_history_changes",
                    (
                        "unknown publish/clone 404 NOT_FOUND; invalid body/overlong note 422; "
                        "infeasible publish/clone 422 VALIDATION_ERROR; locked recalc and "
                        "duplicate publish 422; db/history/reports unchanged"
                    ),
                    (
                        f"statuses={rejection_statuses}; codes=["
                        f"{_error_code(missing_publish)}, {_error_code(missing_clone)}, "
                        f"{_error_code(infeasible_publish)}, {_error_code(infeasible_clone)}, "
                        f"{_error_code(rejected_recalc)}, {_error_code(duplicate_again)}]; "
                        f"validation_ok={rejection_ok}; "
                        f"db_same={state_after_reject == state_before_reject}; "
                        f"history_same={history_after_reject == history_before_reject}; "
                        f"base_unchanged={client.get(f'/api/v1/canteen-reports/{base_id}').json() == published_base}; "
                        f"infeasible_unchanged={client.get(f'/api/v1/canteen-reports/{infeasible_id}').json() == infeasible_before}"
                    ),
                    rejection_ok
                    and state_after_reject == state_before_reject
                    and history_after_reject == history_before_reject
                    and client.get(f"/api/v1/canteen-reports/{base_id}").json()
                    == published_base
                    and client.get(f"/api/v1/canteen-reports/{infeasible_id}").json()
                    == infeasible_before,
                )
            )

            clone_pdf_resp = client.get(
                f"/api/v1/canteen-reports/{clone_one_id}/export.pdf"
            )
            assert clone_pdf_resp.status_code == 200, clone_pdf_resp.text
            clone_pages, clone_a4, clone_title, clone_text, _ = _pdf_info(
                clone_pdf_resp.content
            )
            publish_clone_resp = client.post(
                f"/api/v1/canteen-reports/{clone_one_id}/publish",
                json={"note": "克隆版发布"},
            )
            published_clone = publish_clone_resp.json()
            base_after_clone_publish = client.get(
                f"/api/v1/canteen-reports/{base_id}"
            ).json()
            chain_after_clone_publish = client.get(
                f"/api/v1/canteen-reports/{chain_id}"
            ).json()
            sibling_after_clone_publish = client.get(
                f"/api/v1/canteen-reports/{sibling_id}"
            ).json()
            rows.append(
                _row(
                    "clone_pdf_is_draft_and_publish_states_are_independent",
                    (
                        "clone PDF all A4 with 未发布（草稿）, no locked/note lines; "
                        "publishing clone locks only clone with UTC time; base keeps original "
                        "lock/time/note; chain and sibling remain drafts"
                    ),
                    (
                        f"clone_pdf={clone_pdf_resp.status_code}; pages={clone_pages}; "
                        f"a4={clone_a4}; title={clone_title}; "
                        f"has_draft={'发布状态：未发布（草稿）' in clone_text}; "
                        f"has_locked={'已发布并锁定' in clone_text}; "
                        f"has_note={'发布备注' in clone_text}; "
                        f"publish_clone={publish_clone_resp.status_code}; locked={published_clone.get('locked')}; "
                        f"utc={_is_utc(published_clone.get('published_at'))}; "
                        f"note={published_clone.get('publication_note')}; "
                        f"base_unchanged={base_after_clone_publish == published_base}; "
                        f"chain_draft={chain_after_clone_publish.get('locked') is False}; "
                        f"sibling_draft={sibling_after_clone_publish.get('locked') is False}"
                    ),
                    clone_pdf_resp.status_code == 200
                    and clone_pages > 0
                    and clone_a4 == clone_pages
                    and "发布状态：未发布（草稿）" in clone_text
                    and "已发布并锁定" not in clone_text
                    and "发布备注" not in clone_text
                    and publish_clone_resp.status_code == 200
                    and published_clone.get("locked") is True
                    and _is_utc(published_clone.get("published_at"))
                    and published_clone.get("publication_note") == "克隆版发布"
                    and published_clone.get("summary") == clone_one["summary"]
                    and published_clone.get("menu") == clone_one["menu"]
                    and published_clone.get("parameters") == clone_one["parameters"]
                    and base_after_clone_publish == published_base
                    and chain_after_clone_publish.get("locked") is False
                    and chain_after_clone_publish.get("published_at") is None
                    and sibling_after_clone_publish.get("locked") is False
                    and sibling_after_clone_publish.get("published_at") is None,
                )
            )

            openapi_resp = client.get("/openapi.json")
            schema = openapi_resp.json() if openapi_resp.status_code == 200 else {}
            paths = schema.get("paths", {})
            publish_path = "/api/v1/canteen-reports/{report_id}/publish"
            clone_path = "/api/v1/canteen-reports/{report_id}/clone"
            publish_op = paths.get(publish_path, {}).get("post", {})
            clone_op = paths.get(clone_path, {}).get("post", {})
            components = schema.get("components", {}).get("schemas", {})
            publish_schema: dict[str, Any] = next(
                (
                    value
                    for name, value in components.items()
                    if name.endswith("CanteenPublishRequest")
                ),
                {},
            )
            report_schema: dict[str, Any] = components.get("CanteenReport", {})
            summary_schema: dict[str, Any] = components.get(
                "CanteenReportSummary", {}
            )
            publication_fields = {"locked", "published_at", "publication_note"}
            history = client.get("/api/v1/canteens/canteen-800/reports").json()
            history_by_id = {item["id"]: item for item in history}
            expected_lineage = {
                base_id: (1, None),
                infeasible_id: (2, base_id),
                clone_one_id: (2, base_id),
                chain_id: (3, clone_one_id),
                sibling_id: (2, base_id),
            }
            lineage_ok = set(history_by_id) == set(expected_lineage) and all(
                history_by_id[report_id]["version"] == version
                and history_by_id[report_id]["parent_report_id"] == parent
                for report_id, (version, parent) in expected_lineage.items()
            )
            expected_locks = {
                base_id: (True, "复核<通过> & 归档"),
                infeasible_id: (False, None),
                clone_one_id: (True, "克隆版发布"),
                chain_id: (False, None),
                sibling_id: (False, None),
            }
            locks_ok = all(
                history_by_id[report_id]["locked"] is locked
                and history_by_id[report_id]["publication_note"] == note
                for report_id, (locked, note) in expected_locks.items()
            ) and all(
                item["published_at"] is not None
                if expected_locks[item["id"]][0]
                else item["published_at"] is None
                for item in history
            )
            task_detail = client.get(f"/api/v1/canteen-tasks/{chain_task['id']}")
            canteen_resp = client.get("/api/v1/canteens/canteen-800")
            detail_base = client.get(f"/api/v1/canteen-reports/{base_id}")
            metrics["reports_total"] = len(history)
            rows.append(
                _row(
                    "openapi_history_and_task_expose_release_and_lineage",
                    (
                        "OpenAPI lists POST publish 200 and POST clone 201, request note, "
                        "publication fields on report/summary; history has 5 reports with "
                        "expected version/parent/lock lineage; task/canteen/report routes work"
                    ),
                    (
                        f"openapi={openapi_resp.status_code}; publish_in_openapi={publish_path in paths}; "
                        f"publish_responses={sorted(publish_op.get('responses', {}))}; "
                        f"clone_in_openapi={clone_path in paths}; "
                        f"clone_responses={sorted(clone_op.get('responses', {}))}; "
                        f"publish_fields={sorted(publish_schema.get('properties', {}))}; "
                        f"report_has_publication="
                        f"{publication_fields <= set(report_schema.get('properties', {}))}; "
                        f"summary_has_publication="
                        f"{publication_fields <= set(summary_schema.get('properties', {}))}; "
                        f"history_count={len(history)}; lineage_ok={lineage_ok}; locks_ok={locks_ok}; "
                        f"task_detail={task_detail.status_code}/"
                        f"{task_detail.json().get('kind')}/"
                        f"{task_detail.json().get('source_report_id') == clone_one_id}; "
                        f"base_detail={detail_base.status_code}; canteen={canteen_resp.status_code}"
                    ),
                    openapi_resp.status_code == 200
                    and publish_path in paths
                    and "200" in publish_op.get("responses", {})
                    and clone_path in paths
                    and "201" in clone_op.get("responses", {})
                    and "note" in publish_schema.get("properties", {})
                    and publication_fields
                    <= set(report_schema.get("properties", {}))
                    and publication_fields
                    <= set(summary_schema.get("properties", {}))
                    and len(history) == 5
                    and lineage_ok
                    and locks_ok
                    and task_detail.status_code == 200
                    and task_detail.json().get("kind") == "recalculate"
                    and task_detail.json().get("source_report_id") == clone_one_id
                    and detail_base.status_code == 200
                    and canteen_resp.status_code == 200,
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
            "real FastAPI app + pypdf text extraction; one published/locked baseline plus "
            "infeasible child, two unlocked clone branches, one clone recalc and rejected paths"
        ),
        "metrics": {
            "scenarios_total": len(rows),
            "scenarios_passed": passed,
            "all_passed": passed == len(rows),
            "baseline_version": metrics.get("baseline_version"),
            "published_note": metrics.get("published_note"),
            "chain_version": metrics.get("chain_version"),
            "chain_budget_cents": metrics.get("chain_budget_cents"),
            "base_budget_cents": metrics.get("base_budget_cents"),
            "rejected_count": metrics.get("rejected_count", 0),
            "pdf_draft_pages": metrics.get("pdf_draft_pages", 0),
            "pdf_locked_pages": metrics.get("pdf_locked_pages", 0),
            "reports_total": metrics.get("reports_total", 0),
        },
        "limitations": [
            (
                "Synthetic fixture probe (built-in canteen-800 fixture, 60 dishes); "
                "not real canteen operations, user analytics or procurement approval."
            ),
            (
                "Verification is real FastAPI + temporary SQLite API/state assertions "
                "plus pypdf text extraction; no frontend UI, browser flow, visual PDF "
                "rendering/print check, PDF/A archival or accessibility tagging was run."
            ),
            (
                "Publish locks are immutable: there is no unlock endpoint; cloning creates "
                "unlocked branches with DAG version semantics (sibling clones share a "
                "version number with different report ids), not a globally monotonic version."
            ),
            (
                "The async task manager is an in-process ThreadPoolExecutor with a "
                "non-durable queue; locked recalculation rejection is process-local and "
                "not a crash-recovery guarantee."
            ),
            (
                "Migration 0010 is covered by a real SQLite Alembic upgrade/downgrade "
                "test; the PostgreSQL live stack was not rebuilt or re-verified here."
            ),
            (
                "No account/authentication system exists: publish/clone is scoped by "
                "report_id resource scope; production access-log redaction and reverse "
                "proxy hardening were not verified."
            ),
            (
                "Chinese PDF text uses ReportLab built-in STSong-Light CID font (not "
                "embedded); rendering depends on viewer CJK font support and was not "
                "verified in external viewers."
            ),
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
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g20"))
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
        "command": f"python -m shiheng.evaluation.g20_canteen_release_eval --out-dir {out_dir.as_posix()}",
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
            "Canteen report ids are random per run, so report hashes/ids change on re-run; "
            "scenario rows record booleans/counts rather than raw ids.",
            "summary.json and scenarios.csv are the evidence; manifest records their hashes.",
        ],
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    failed = [row["scenario"] for row in rows if not row["passed"]]
    print(
        json.dumps(
            {
                "out_dir": out_dir.as_posix(),
                "scenarios_total": len(rows),
                "scenarios_passed": len(rows) - len(failed),
                "failed": failed,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())