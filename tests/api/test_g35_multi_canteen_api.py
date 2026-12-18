"""G35 multi-canteen and regional configuration API tests."""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from shiheng.api.config import Settings
from shiheng.api.main import create_app


@pytest.fixture()
def client() -> TestClient:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g35-canteen-", dir=Path("tests")))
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


def _wait_task(client: TestClient, task_id: str, timeout: float = 90.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < deadline:
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {last}")


def test_list_and_filter_canteens_exposes_regions(client: TestClient) -> None:
    listing = client.get("/api/v1/canteens")
    assert listing.status_code == 200
    rows = listing.json()
    assert [row["id"] for row in rows] == [
        "canteen-800",
        "canteen-500-east",
        "canteen-320-south",
    ]
    assert [(row["region"], row["diner_count"]) for row in rows] == [
        ("CN", 800),
        ("CN-SH", 500),
        ("CN-GD", 320),
    ]
    assert rows[1]["region_label"] == "华东示例区（合成）"

    filtered = client.get("/api/v1/canteens", params={"region": "CN-SH"})
    assert filtered.status_code == 200
    assert [row["id"] for row in filtered.json()] == ["canteen-500-east"]
    assert client.get("/api/v1/canteens", params={"region": "CN-ZZ"}).json() == []

    detail = client.get("/api/v1/canteens/canteen-500-east")
    assert detail.status_code == 200
    body = detail.json()
    assert body["region"] == "CN-SH"
    assert body["region_label"] == "华东示例区（合成）"
    assert body["diner_count"] == 500
    assert body["dish_count"] == 60
    assert body["standards_count"] == 27
    assert len(body["capacity"]) == 3

    assert client.get("/api/v1/canteens/nope").status_code == 404
    assert client.post("/api/v1/canteens/nope/reports").status_code == 404


def test_non_default_canteen_report_routes_history_release_export_and_recalc(
    client: TestClient,
) -> None:
    canteen_id = "canteen-320-south"
    started = client.post(f"/api/v1/canteens/{canteen_id}/reports")
    assert started.status_code == 202, started.text
    task = started.json()
    assert task["canteen_id"] == canteen_id

    done = _wait_task(client, task["id"])
    assert done["status"] == "succeeded", done
    report_id = done["report_id"]
    assert report_id

    report_response = client.get(f"/api/v1/canteen-reports/{report_id}")
    assert report_response.status_code == 200
    report = report_response.json()
    assert report["canteen_id"] == canteen_id
    assert report["canteen_name"] == "示例企业食堂·华南（合成 320 人）"
    assert report["status"] == "ok"
    assert report["consistent"] is True
    assert report["summary"]["diner_count"] == 320
    assert report["summary"]["total_cost_cents"] <= report["summary"]["total_budget_cents"]
    servings = {
        dish["servings"]
        for day in report["menu"]
        for meal in day["meals"]
        for dish in meal["dishes"]
    }
    assert servings == {320}

    assert client.get("/api/v1/canteens/canteen-800/reports").json() == []
    south_history = client.get(f"/api/v1/canteens/{canteen_id}/reports")
    assert south_history.status_code == 200
    assert [row["id"] for row in south_history.json()] == [report_id]

    comparison = client.get(f"/api/v1/canteen-reports/{report_id}/baseline-comparison")
    assert comparison.status_code == 200
    comparison_body = comparison.json()
    assert comparison_body["canteen_id"] == canteen_id
    assert comparison_body["candidate"]["total_cost_cents"] <= comparison_body[
        "candidate"
    ]["total_budget_cents"]

    pdf = client.get(f"/api/v1/canteen-reports/{report_id}/export.pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF-")

    published = client.post(
        f"/api/v1/canteen-reports/{report_id}/publish",
        json={"note": "G35 多食堂发布"},
    )
    assert published.status_code == 200
    assert published.json()["locked"] is True

    # Routing by report id reaches the south service: locked recalc is 422, not 404.
    recalculate = client.post(
        f"/api/v1/canteen-reports/{report_id}/recalculate",
        json={"budget": {"total_budget_cny": "140000.00"}},
    )
    assert recalculate.status_code == 422
    assert recalculate.json()["error"]["code"] == "VALIDATION_ERROR"

    cloned = client.post(f"/api/v1/canteen-reports/{report_id}/clone")
    assert cloned.status_code == 201
    clone_body = cloned.json()
    assert clone_body["canteen_id"] == canteen_id
    assert clone_body["parent_report_id"] == report_id
    assert clone_body["locked"] is False
    assert clone_body["version"] == 2

    updated_history = client.get(f"/api/v1/canteens/{canteen_id}/reports")
    assert {row["id"] for row in updated_history.json()} == {report_id, clone_body["id"]}