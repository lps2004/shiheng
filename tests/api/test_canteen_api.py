"""Canteen report API tests (P0 report-only)."""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shiheng.api.config import Settings
from shiheng.api.main import create_app


@pytest.fixture()
def client() -> TestClient:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-canteen-api-", dir=Path("tests")))
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'api.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=8,
    )
    try:
        with TestClient(create_app(settings)) as test_client:
            yield test_client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _wait_task(client: TestClient, task_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {last}")


def test_canteen_catalog_endpoints(client: TestClient) -> None:
    listing = client.get("/api/v1/canteens")
    assert listing.status_code == 200
    rows = listing.json()
    assert [row["id"] for row in rows] == [
        "canteen-800",
        "canteen-500-east",
        "canteen-320-south",
    ]
    assert rows[0]["diner_count"] == 800
    assert rows[0]["region"] == "CN"
    assert rows[0]["region_label"] == "全国基准（合成）"
    assert rows[0]["currency"] == "CNY"
    assert rows[0]["days"] == 28

    detail = client.get("/api/v1/canteens/canteen-800")
    assert detail.status_code == 200
    body = detail.json()
    assert body["dish_count"] == 60
    assert body["standards_count"] == 27
    assert len(body["capacity"]) == 3
    assert body["meal_rules"]["lunch"]["min_dishes"] == 4

    missing = client.get("/api/v1/canteens/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    assert client.post("/api/v1/canteens/nope/reports").status_code == 404


def test_start_report_task_and_fetch_report(client: TestClient) -> None:
    started = client.post("/api/v1/canteens/canteen-800/reports")
    assert started.status_code == 202, started.text
    task = started.json()
    assert task["canteen_id"] == "canteen-800"
    assert task["status"] in ("queued", "running", "succeeded")

    done = _wait_task(client, task["id"])
    assert done["status"] == "succeeded", done
    assert done["report_id"]
    assert done["finished_at"]

    report_response = client.get(f"/api/v1/canteen-reports/{done['report_id']}")
    assert report_response.status_code == 200
    report = report_response.json()
    assert report["status"] == "ok"
    assert report["consistent"] is True
    assert len(report["menu"]) == 28
    assert len(report["nutrition_checks"]) == 756
    assert len(report["capacity"]) == 84
    assert report["violations"] == []
    summary = report["summary"]
    assert summary["entries"] == summary["unique_dishes"] or summary["entries"] > 0
    assert summary["nutrition_passed"] == summary["nutrition_checks"]
    assert summary["nutrition_pass_rate"] == 1.0
    assert summary["total_cost_cents"] <= summary["total_budget_cents"]
    assert 0 < summary["budget_utilization"] <= 1.0
    assert report["packaging"]

    history = client.get("/api/v1/canteens/canteen-800/reports")
    assert history.status_code == 200
    rows = history.json()
    assert len(rows) == 1
    assert rows[0]["id"] == done["report_id"]
    assert rows[0]["status"] == "ok"
    assert rows[0]["total_cost_cents"] == summary["total_cost_cents"]

    assert client.get("/api/v1/canteen-reports/nope").status_code == 404
    assert client.get("/api/v1/canteen-tasks/nope").status_code == 404

    # retry only makes sense for failed/cancelled tasks
    retry = client.post(f"/api/v1/canteen-tasks/{task['id']}/retry")
    assert retry.status_code == 422
    assert retry.json()["error"]["code"] == "VALIDATION_ERROR"