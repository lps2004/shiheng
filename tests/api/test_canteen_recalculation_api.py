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
        tempfile.mkdtemp(prefix="shiheng-canteen-recalc-api-", dir=Path("tests"))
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


def _text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "".join(
        "".join((page.extract_text() or "") for page in reader.pages).split()
    )


def test_recalculate_api_creates_versioned_report_with_pdf_and_openapi() -> None:
    with _api() as client:
        base = _generate_report(client)
        base_id = base["id"]
        assert base["version"] == 1
        assert base["parent_report_id"] is None
        assert base["adjustments"] == []
        assert base["parameters"]["total_budget_cny"] == "380000.00"

        started = client.post(
            f"/api/v1/canteen-reports/{base_id}/recalculate",
            json={"budget": {"total_budget_cny": "360000.00"}},
        )
        assert started.status_code == 202, started.text
        task_payload = started.json()
        assert task_payload["kind"] == "recalculate"
        assert task_payload["source_report_id"] == base_id
        assert task_payload["canteen_id"] == "canteen-800"
        assert task_payload["status"] in {"queued", "running", "succeeded"}

        task = _wait_task(client, task_payload["id"])
        assert task["status"] == "succeeded", task
        assert task["kind"] == "recalculate"
        assert task["source_report_id"] == base_id
        derived_id = task["report_id"]
        assert derived_id and derived_id != base_id

        derived_resp = client.get(f"/api/v1/canteen-reports/{derived_id}")
        assert derived_resp.status_code == 200, derived_resp.text
        derived = derived_resp.json()
        assert derived["status"] == "ok"
        assert derived["consistent"] is True
        assert derived["version"] == 2
        assert derived["parent_report_id"] == base_id
        assert derived["summary"]["total_budget_cents"] == 36_000_000
        assert derived["summary"]["nutrition_passed"] == derived["summary"]["nutrition_checks"]
        assert derived["adjustments"] == [
            {
                "kind": "budget",
                "target": "total_budget",
                "before": {"total_budget_cny": "380000.00"},
                "after": {"total_budget_cny": "360000.00"},
                "summary": "总预算 ¥380000.00 → ¥360000.00",
            }
        ]
        assert derived["parameters"]["total_budget_cny"] == "360000.00"

        base_after = client.get(f"/api/v1/canteen-reports/{base_id}").json()
        assert base_after["version"] == 1
        assert base_after["parent_report_id"] is None
        assert base_after["adjustments"] == []
        assert base_after["parameters"]["total_budget_cny"] == "380000.00"
        assert base_after["summary"]["total_budget_cents"] == 38_000_000

        history = client.get("/api/v1/canteens/canteen-800/reports")
        assert history.status_code == 200
        by_id = {item["id"]: item for item in history.json()}
        assert set(by_id) == {base_id, derived_id}
        assert by_id[base_id]["version"] == 1
        assert by_id[base_id]["parent_report_id"] is None
        assert by_id[derived_id]["version"] == 2
        assert by_id[derived_id]["parent_report_id"] == base_id

        pdf = client.get(f"/api/v1/canteen-reports/{derived_id}/export.pdf")
        assert pdf.status_code == 200, pdf.text
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF-")
        text = _text(pdf.content)
        assert "修订版本：v2" in text
        assert f"父报告：{base_id}" in text
        assert "调整记录" in text
        assert "总预算¥380000.00→¥360000.00" in text
        assert "报告摘要" in text
        base_pdf = client.get(f"/api/v1/canteen-reports/{base_id}/export.pdf")
        assert base_pdf.status_code == 200
        assert "修订版本：v1" in _text(base_pdf.content)
        assert "调整记录" not in _text(base_pdf.content)

        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        schema = openapi.json()
        operation = schema["paths"][
            "/api/v1/canteen-reports/{report_id}/recalculate"
        ]["post"]
        assert "202" in operation["responses"]
        schemas = schema["components"]["schemas"]
        request_schema = next(
            value
            for name, value in schemas.items()
            if name.endswith("CanteenRecalculationRequest")
        )
        assert {"budget", "standards", "capacities", "dish_swaps"} <= set(
            request_schema["properties"]
        )
        report_schema = next(
            value
            for name, value in schemas.items()
            if name == "CanteenReport"
        )
        assert {
            "version",
            "parent_report_id",
            "adjustments",
            "parameters",
        } <= set(report_schema["properties"])
        assert client.get(f"/api/v1/canteen-reports/{base_id}").status_code == 200
        assert client.get("/api/v1/canteens/canteen-800").status_code == 200


def test_recalculation_rejections_leave_no_new_reports() -> None:
    with _api() as client:
        base = _generate_report(client)
        base_id = base["id"]
        base_before = client.get(f"/api/v1/canteen-reports/{base_id}").json()
        valid_budget = {"budget": {"total_budget_cny": "360000.00"}}

        missing = client.post(
            "/api/v1/canteen-reports/creport-missing/recalculate",
            json=valid_budget,
        )
        assert missing.status_code == 404
        assert missing.headers["content-type"] == "application/json"
        assert missing.json() == {
            "error": {
                "code": "NOT_FOUND",
                "message": "unknown canteen report: creport-missing",
                "details": {},
            }
        }

        invalid_payloads = [
            {},
            {"budget": {"total_budget_cny": "360000.00"}, "extra": 1},
            {
                "standards": [
                    {
                        "meal_type": "lunch",
                        "nutrient": "energy_kcal",
                        "min_value": 1000,
                        "max_value": 900,
                    }
                ]
            },
            {"capacities": [{"meal_type": "lunch", "labor_count": 0}]},
        ]
        for payload in invalid_payloads:
            response = client.post(
                f"/api/v1/canteen-reports/{base_id}/recalculate", json=payload
            )
            assert response.status_code == 422, (payload, response.text)

        bad_swap = client.post(
            f"/api/v1/canteen-reports/{base_id}/recalculate",
            json={
                "dish_swaps": [
                    {
                        "day": 1,
                        "meal": "lunch",
                        "from_dish_id": "c_ld_not_in_menu",
                        "to_dish_id": "c_ld_chicken_broccoli",
                    }
                ]
            },
        )
        assert bad_swap.status_code == 422, bad_swap.text
        body = bad_swap.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert "not scheduled" in body["error"]["message"]

        history = client.get("/api/v1/canteens/canteen-800/reports").json()
        assert len(history) == 1
        assert history[0]["id"] == base_id
        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == base_before

        infeasible_task_start = client.post(
            f"/api/v1/canteen-reports/{base_id}/recalculate",
            json={"budget": {"total_budget_cny": "1.00"}},
        )
        assert infeasible_task_start.status_code == 202
        infeasible_task = _wait_task(client, infeasible_task_start.json()["id"])
        assert infeasible_task["status"] == "succeeded", infeasible_task
        infeasible_id = infeasible_task["report_id"]
        infeasible = client.get(f"/api/v1/canteen-reports/{infeasible_id}").json()
        assert infeasible["status"] == "infeasible"
        assert infeasible["version"] == 2
        assert infeasible["parent_report_id"] == base_id
        assert infeasible["menu"] == []
        assert "cost" in infeasible["conflict_diagnosis"]["conflict_groups"]

        from_infeasible = client.post(
            f"/api/v1/canteen-reports/{infeasible_id}/recalculate",
            json=valid_budget,
        )
        assert from_infeasible.status_code == 422, from_infeasible.text
        error = from_infeasible.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert "only consistent ok canteen reports can be recalculated" in error["message"]

        final_history = client.get("/api/v1/canteens/canteen-800/reports").json()
        assert {item["id"] for item in final_history} == {base_id, infeasible_id}
        assert client.get(f"/api/v1/canteen-reports/{base_id}").json() == base_before