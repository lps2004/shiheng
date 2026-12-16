from __future__ import annotations

import io
import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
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
        tempfile.mkdtemp(prefix="shiheng-canteen-pdf-api-", dir=Path("tests"))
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


def _generate_report(client: TestClient) -> dict[str, Any]:
    created = client.post("/api/v1/canteens/canteen-800/reports")
    assert created.status_code == 202, created.text
    task_id = created.json()["id"]
    for _ in range(200):
        task = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert task.status_code == 200, task.text
        payload = task.json()
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            break
        time.sleep(0.15)
    assert payload["status"] == "succeeded", payload
    assert payload["report_id"]
    report = client.get(f"/api/v1/canteen-reports/{payload['report_id']}")
    assert report.status_code == 200, report.text
    return report.json()


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "".join("".join((page.extract_text() or "") for page in reader.pages).split())


def test_canteen_report_pdf_api_contract_headers_content_and_openapi() -> None:
    with _api() as client:
        report = _generate_report(client)
        report_id = report["id"]
        assert report["status"] == "ok"

        response = client.get(f"/api/v1/canteen-reports/{report_id}/export.pdf")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert (
            response.headers["content-disposition"]
            == f'attachment; filename="shiheng-canteen-report-{report_id}.pdf"'
        )
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["pragma"] == "no-cache"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert response.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(response.content))
        assert len(reader.pages) >= 8
        assert reader.metadata is not None
        assert reader.metadata.title == "食衡 食堂 28 天菜单报告"
        text = _text(response.content)
        assert "食衡·食堂28天菜单报告" in text
        assert f"报告编号：{report_id}" in text
        assert "报告摘要" in text
        assert "28天菜单" in text
        assert "营养报告" in text
        assert "成本报告" in text
        assert "采购包装与浪费" in text
        assert "产能与工时" in text
        assert "约束与一致性" in text

        assert client.get(f"/api/v1/canteen-reports/{report_id}").status_code == 200
        assert client.get("/api/v1/canteens/canteen-800").status_code == 200
        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        operation = openapi.json()["paths"][
            "/api/v1/canteen-reports/{report_id}/export.pdf"
        ]["get"]
        assert "application/pdf" in operation["responses"]["200"]["content"]


def test_canteen_report_pdf_api_unknown_report_returns_json_404() -> None:
    with _api() as client:
        missing = client.get("/api/v1/canteen-reports/creport-missing/export.pdf")

        assert missing.status_code == 404
        assert missing.headers["content-type"] == "application/json"
        body = missing.json()
        assert body["error"]["code"] == "NOT_FOUND"
        assert body["error"]["message"] == "unknown canteen report: creport-missing"
        same = client.get("/api/v1/canteen-reports/creport-missing")
        assert same.status_code == 404
        assert same.json() == body