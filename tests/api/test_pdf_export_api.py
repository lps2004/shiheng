from __future__ import annotations

import io
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pypdf import PdfReader

from shiheng.api.config import Settings
from shiheng.api.main import create_app


@contextmanager
def _api() -> Iterator[TestClient]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-pdf-api-", dir=Path("tests")))
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'api.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=1,
    )
    try:
        with TestClient(create_app(settings)) as client:
            yield client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _create_plan(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0}
    )
    assert response.status_code == 201, response.text
    plan: dict[str, Any] = response.json()["plan"]
    return plan


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "".join("".join((page.extract_text() or "") for page in reader.pages).split())


def test_owner_pdf_export_api_contract_and_headers() -> None:
    with _api() as client:
        plan = _create_plan(client)
        plan_id = plan["id"]

        response = client.get(f"/api/v1/plans/{plan_id}/export.pdf")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert (
            response.headers["content-disposition"]
            == f'attachment; filename="shiheng-plan-{plan_id}-v1.pdf"'
        )
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["pragma"] == "no-cache"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert response.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(response.content))
        assert len(reader.pages) >= 2
        text = _text(response.content)
        assert "食衡·家庭周计划" in text
        assert "家庭：两口之家（2人）" in text
        assert f"计划编号：{plan_id}" in text
        assert "一周菜单" in text
        assert "采购清单" in text

        assert client.get(f"/api/v1/plans/{plan_id}").status_code == 200
        missing = client.get("/api/v1/plans/plan_missing/export.pdf")
        assert missing.status_code == 404
        assert "PDF" not in missing.headers["content-type"]


def test_shared_pdf_export_api_whitelist_headers_and_revocation() -> None:
    with _api() as client:
        plan = _create_plan(client)
        plan_id = plan["id"]
        created = client.post(f"/api/v1/plans/{plan_id}/share-links", json={})
        assert created.status_code == 201, created.text
        token = created.json()["token"]
        share_id = created.json()["link"]["id"]

        response = client.get(f"/api/v1/shared/plans/{token}/export.pdf")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="shiheng-shared-plan.pdf"'
        )
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["pragma"] == "no-cache"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert response.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(response.content))
        assert len(reader.pages) >= 2
        text = _text(response.content)
        assert "食衡·共享家庭周计划" in text
        assert "共享链接到期时间：" in text
        assert "一周菜单" in text
        assert "采购清单" in text
        for forbidden in (
            plan_id,
            token,
            share_id,
            "h1",
            "两口之家",
            "丈夫",
            "妻子",
            "预算",
            "过敏原",
        ):
            assert forbidden not in text
        for secret in (plan_id, token, share_id):
            assert secret.encode() not in response.content

        revoked = client.delete(f"/api/v1/households/h1/share-links/{share_id}")
        assert revoked.status_code == 200
        gone = client.get(f"/api/v1/shared/plans/{token}/export.pdf")
        unknown = client.get(
            "/api/v1/shared/plans/not-a-real-token-xxxxxxxxxxxxxxxx/export.pdf"
        )
        assert gone.status_code == 404
        assert unknown.status_code == 404
        assert gone.json() == unknown.json()
        assert gone.json()["error"]["code"] == "NOT_FOUND"
        assert gone.json()["error"]["message"] == "share link unavailable"
        assert gone.headers["content-type"] == "application/json"