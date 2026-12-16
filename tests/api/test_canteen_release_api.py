from __future__ import annotations

import io
import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pypdf import PdfReader

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app


@contextmanager
def _api() -> Iterator[TestClient]:
    temp_dir = Path(
        tempfile.mkdtemp(prefix="shiheng-canteen-release-api-", dir=Path("tests"))
    )
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'api.db'}",
        auto_create_tables=True,
        default_time_limit_s=5.0,
        solver_workers=4,
    )
    try:
        with TestClient(
            create_app(settings, embedder=HashingEmbeddingClient())
        ) as client:
            yield client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _wait_task(client: TestClient, task_id: str) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for _ in range(240):
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        payload = response.json()
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {payload}")


def _generate_report(client: TestClient) -> dict[str, Any]:
    created = client.post("/api/v1/canteens/canteen-800/reports")
    assert created.status_code == 202, created.text
    task = _wait_task(client, created.json()["id"])
    assert task["status"] == "succeeded", task
    report = client.get(f"/api/v1/canteen-reports/{task['report_id']}")
    assert report.status_code == 200, report.text
    return report.json()


def _recalculate(
    client: TestClient,
    report_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    started = client.post(
        f"/api/v1/canteen-reports/{report_id}/recalculate",
        json=payload,
    )
    assert started.status_code == 202, started.text
    task = _wait_task(client, started.json()["id"])
    assert task["status"] == "succeeded", task
    report = client.get(f"/api/v1/canteen-reports/{task['report_id']}")
    assert report.status_code == 200, report.text
    return report.json()


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "".join(
        "".join((page.extract_text() or "") for page in reader.pages).split()
    )


def _assert_utc_timestamp(value: str) -> None:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)


def test_publish_clone_api_locks_report_and_allows_new_version_with_pdf_and_openapi() -> None:
    with _api() as client:
        base = _generate_report(client)
        base_id = base["id"]
        assert base["locked"] is False
        assert base["published_at"] is None
        assert base["publication_note"] is None

        draft_pdf = client.get(f"/api/v1/canteen-reports/{base_id}/export.pdf")
        assert draft_pdf.status_code == 200, draft_pdf.text
        draft_text = _text(draft_pdf.content)
        assert "发布状态：未发布（草稿）" in draft_text
        assert "已发布并锁定" not in draft_text

        published_resp = client.post(
            f"/api/v1/canteen-reports/{base_id}/publish",
            json={"note": " 复核<通过> & 归档 "},
        )
        assert published_resp.status_code == 200, published_resp.text
        published = published_resp.json()
        assert published["id"] == base_id
        assert published["locked"] is True
        assert published["publication_note"] == "复核<通过> & 归档"
        _assert_utc_timestamp(published["published_at"])
        assert published["status"] == base["status"]
        assert published["summary"] == base["summary"]
        assert published["menu"] == base["menu"]
        assert published["parameters"] == base["parameters"]

        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == published
        history = client.get("/api/v1/canteens/canteen-800/reports")
        assert history.status_code == 200
        by_id = {item["id"]: item for item in history.json()}
        assert set(by_id) == {base_id}
        assert by_id[base_id]["locked"] is True
        assert by_id[base_id]["published_at"] == published["published_at"]
        assert by_id[base_id]["publication_note"] == "复核<通过> & 归档"

        published_pdf = client.get(f"/api/v1/canteen-reports/{base_id}/export.pdf")
        assert published_pdf.status_code == 200, published_pdf.text
        published_text = _text(published_pdf.content)
        assert "发布状态：已发布并锁定" in published_text
        assert "发布时间：" in published_text
        assert "发布备注：复核<通过>&归档" in published_text
        assert "未发布（草稿）" not in published_text

        duplicate = client.post(
            f"/api/v1/canteen-reports/{base_id}/publish",
            json={"note": "二次发布"},
        )
        assert duplicate.status_code == 422, duplicate.text
        duplicate_error = duplicate.json()["error"]
        assert duplicate_error["code"] == "VALIDATION_ERROR"
        assert "already locked" in duplicate_error["message"]
        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == published

        locked_recalc = client.post(
            f"/api/v1/canteen-reports/{base_id}/recalculate",
            json={"budget": {"total_budget_cny": "360000.00"}},
        )
        assert locked_recalc.status_code == 422, locked_recalc.text
        locked_error = locked_recalc.json()["error"]
        assert locked_error["code"] == "VALIDATION_ERROR"
        assert "locked and cannot be recalculated" in locked_error["message"]
        assert len(client.get("/api/v1/canteens/canteen-800/reports").json()) == 1

        clone_resp = client.post(f"/api/v1/canteen-reports/{base_id}/clone")
        assert clone_resp.status_code == 201, clone_resp.text
        clone = clone_resp.json()
        clone_id = clone["id"]
        assert clone_id.startswith("creport-")
        assert clone_id != base_id
        assert clone["version"] == 2
        assert clone["parent_report_id"] == base_id
        assert clone["locked"] is False
        assert clone["published_at"] is None
        assert clone["publication_note"] is None
        assert clone["adjustments"] == []
        assert clone["status"] == base["status"]
        assert clone["consistent"] is True
        assert clone["summary"] == base["summary"]
        assert clone["menu"] == base["menu"]
        assert clone["parameters"] == base["parameters"]
        assert client.get(f"/api/v1/canteen-reports/{clone_id}").json() == clone
        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == published

        clone_pdf = client.get(f"/api/v1/canteen-reports/{clone_id}/export.pdf")
        assert clone_pdf.status_code == 200, clone_pdf.text
        clone_pdf_text = _text(clone_pdf.content)
        assert "发布状态：未发布（草稿）" in clone_pdf_text
        assert "已发布并锁定" not in clone_pdf_text
        assert "发布备注" not in clone_pdf_text

        version_three = _recalculate(
            client,
            clone_id,
            {"budget": {"total_budget_cny": "360000.00"}},
        )
        version_three_id = version_three["id"]
        assert version_three["status"] == "ok"
        assert version_three["consistent"] is True
        assert version_three["version"] == 3
        assert version_three["parent_report_id"] == clone_id
        assert version_three["locked"] is False
        assert version_three["summary"]["total_budget_cents"] == 36_000_000
        base_after = client.get(f"/api/v1/canteen-reports/{base_id}").json()
        assert base_after == published
        assert base_after["summary"]["total_budget_cents"] == 38_000_000

        # Publishing without a request body is allowed and leaves the note empty.
        no_body_publish = client.post(
            f"/api/v1/canteen-reports/{version_three_id}/publish"
        )
        assert no_body_publish.status_code == 200, no_body_publish.text
        locked_v3 = no_body_publish.json()
        assert locked_v3["locked"] is True
        assert locked_v3["publication_note"] is None
        _assert_utc_timestamp(locked_v3["published_at"])

        final_history = client.get("/api/v1/canteens/canteen-800/reports").json()
        latest = {item["id"]: item for item in final_history}
        assert set(latest) == {base_id, clone_id, version_three_id}
        assert latest[version_three_id]["locked"] is True
        assert latest[version_three_id]["publication_note"] is None

        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        schema = openapi.json()
        publish_operation = schema["paths"][
            "/api/v1/canteen-reports/{report_id}/publish"
        ]["post"]
        assert "200" in publish_operation["responses"]
        clone_operation = schema["paths"][
            "/api/v1/canteen-reports/{report_id}/clone"
        ]["post"]
        assert "201" in clone_operation["responses"]
        schemas = schema["components"]["schemas"]
        publish_schema = next(
            value
            for name, value in schemas.items()
            if name.endswith("CanteenPublishRequest")
        )
        assert "note" in publish_schema["properties"]
        publication_fields = {"locked", "published_at", "publication_note"}
        assert publication_fields <= set(schemas["CanteenReport"]["properties"])
        assert publication_fields <= set(
            schemas["CanteenReportSummary"]["properties"]
        )
        assert client.get(f"/api/v1/canteen-reports/{base_id}").status_code == 200
        assert client.get("/api/v1/canteens/canteen-800").status_code == 200


def test_release_rejections_leave_no_new_reports_or_state_changes() -> None:
    with _api() as client:
        base = _generate_report(client)
        base_id = base["id"]
        infeasible = _recalculate(
            client,
            base_id,
            {"budget": {"total_budget_cny": "1.00"}},
        )
        infeasible_id = infeasible["id"]
        assert infeasible["status"] == "infeasible"
        base_before = client.get(f"/api/v1/canteen-reports/{base_id}").json()
        infeasible_before = client.get(
            f"/api/v1/canteen-reports/{infeasible_id}"
        ).json()
        history_before = client.get("/api/v1/canteens/canteen-800/reports").json()
        assert {item["id"] for item in history_before} == {base_id, infeasible_id}

        missing_publish = client.post(
            "/api/v1/canteen-reports/creport-missing/publish",
            json={"note": "x"},
        )
        assert missing_publish.status_code == 404
        assert missing_publish.json() == {
            "error": {
                "code": "NOT_FOUND",
                "message": "unknown canteen report: creport-missing",
                "details": {},
            }
        }
        missing_clone = client.post("/api/v1/canteen-reports/creport-missing/clone")
        assert missing_clone.status_code == 404
        assert missing_clone.json()["error"]["code"] == "NOT_FOUND"

        for invalid_payload in (
            {"note": "备" * 201},
            {"note": "ok", "extra": 1},
            {"note": 123},
        ):
            response = client.post(
                f"/api/v1/canteen-reports/{base_id}/publish",
                json=invalid_payload,
            )
            assert response.status_code == 422, (invalid_payload, response.text)

        infeasible_publish = client.post(
            f"/api/v1/canteen-reports/{infeasible_id}/publish"
        )
        assert infeasible_publish.status_code == 422, infeasible_publish.text
        error = infeasible_publish.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert "only consistent ok canteen reports can be published" in error["message"]
        infeasible_clone = client.post(
            f"/api/v1/canteen-reports/{infeasible_id}/clone"
        )
        assert infeasible_clone.status_code == 422, infeasible_clone.text
        error = infeasible_clone.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert "only consistent ok canteen reports can be cloned" in error["message"]

        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == base_before
        assert (
            client.get(f"/api/v1/canteen-reports/{infeasible_id}").json()
            == infeasible_before
        )
        assert (
            client.get("/api/v1/canteens/canteen-800/reports").json()
            == history_before
        )

        publish_base = client.post(
            f"/api/v1/canteen-reports/{base_id}/publish",
            json={"note": "锁定基线"},
        )
        assert publish_base.status_code == 200, publish_base.text
        locked_base = publish_base.json()
        assert locked_base["locked"] is True

        locked_recalc = client.post(
            f"/api/v1/canteen-reports/{base_id}/recalculate",
            json={"budget": {"total_budget_cny": "360000.00"}},
        )
        assert locked_recalc.status_code == 422, locked_recalc.text
        assert locked_recalc.json()["error"]["code"] == "VALIDATION_ERROR"
        history_after = client.get("/api/v1/canteens/canteen-800/reports").json()
        assert {item["id"] for item in history_after} == {base_id, infeasible_id}
        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == locked_base
        assert (
            client.get(f"/api/v1/canteen-reports/{infeasible_id}").json()
            == infeasible_before
        )