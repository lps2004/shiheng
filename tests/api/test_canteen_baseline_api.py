"""API tests for FR-C-14/FR-E-12 cost objective and baseline comparison."""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.canteen.baseline import build_rule_baseline_draft
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.verifier import verify_cycle_menu


@contextmanager
def _api() -> Iterator[TestClient]:
    temp_dir = Path(
        tempfile.mkdtemp(prefix="shiheng-g22-baseline-api-", dir=Path("tests"))
    )
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'api.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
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
    for _ in range(300):
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        payload = response.json()
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {payload}")


def _generate(client: TestClient, *, objective: str | None = None) -> dict[str, Any]:
    params = {"objective": objective} if objective is not None else None
    created = client.post("/api/v1/canteens/canteen-800/reports", params=params)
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


def _baseline_cost_cents() -> int:
    catalog = load_canteen_catalog()
    return verify_cycle_menu(catalog, build_rule_baseline_draft(catalog)).total_cost_cents


def test_cost_objective_report_and_baseline_comparison_api() -> None:
    baseline_cost = _baseline_cost_cents()
    with _api() as client:
        report = _generate(client, objective="cost")
        report_id = report["id"]
        assert report["status"] == "ok"
        assert report["consistent"] is True
        assert report["objective_mode"] == "cost"
        assert report["solver_status"] in {"optimal", "feasible"}
        assert report["summary"]["nutrition_checks"] == 756
        assert report["summary"]["nutrition_passed"] == 756
        assert report["summary"]["total_cost_cents"] < baseline_cost

        compared = client.get(
            f"/api/v1/canteen-reports/{report_id}/baseline-comparison"
        )
        assert compared.status_code == 200, compared.text
        body = compared.json()
        assert body["report_id"] == report_id
        assert body["canteen_id"] == "canteen-800"
        assert body["synthetic"] is True
        assert body["candidate"]["source"] == "persisted_report"
        assert body["candidate"]["objective_mode"] == "cost"
        assert body["candidate"]["total_cost_cents"] == report["summary"]["total_cost_cents"]
        assert body["baseline"]["objective_mode"] == "rule"
        assert body["baseline"]["total_cost_cents"] == baseline_cost
        assert body["baseline"]["verified"] is True
        assert body["candidate"]["verified"] is True
        assert body["baseline"]["nutrition_passed"] == 756
        assert body["candidate"]["nutrition_passed"] == 756
        assert body["delta_cents"] == baseline_cost - report["summary"]["total_cost_cents"]
        assert body["delta_cents"] > 0
        assert body["savings_pct"] == round(
            body["delta_cents"] / baseline_cost * 100, 4
        )
        fairness = body["fairness"]
        assert fairness["same_fixture_catalog"] is True
        assert fairness["same_parameter_snapshot"] is True
        assert fairness["same_meal_rules"] is True
        assert fairness["same_nutrition_standards"] is True
        assert fairness["same_budget_limits"] is True
        assert fairness["same_capacity_labor_limits"] is True
        assert fairness["same_repetition_cuisine_rules"] is True
        assert fairness["same_diner_count_days"] is True
        assert fairness["both_independently_verified"] is True
        assert fairness["nutrition_equivalent"] is True
        assert len(body["sensitivity"]) == 5
        for row in body["sensitivity"]:
            assert row["candidate_cost_cents"] < row["baseline_cost_cents"]
            assert row["delta_cents"] == (
                row["baseline_cost_cents"] - row["candidate_cost_cents"]
            )
            assert row["savings_pct"] == round(
                row["delta_cents"] / row["baseline_cost_cents"] * 100, 4
            )
            assert row["nutrition_unchanged"] is True
            assert row["candidate_nutrition_pass_rate"] == 1.0
            assert row["baseline_nutrition_pass_rate"] == 1.0
        assert body["sensitivity_min_savings_pct"] == min(
            row["savings_pct"] for row in body["sensitivity"]
        )
        assert body["sensitivity_max_savings_pct"] == max(
            row["savings_pct"] for row in body["sensitivity"]
        )
        assert body["sensitivity_min_savings_pct"] > 0
        assert any("Synthetic fixture" in caveat for caveat in body["caveats"])
        assert any("cost objective" in caveat for caveat in body["caveats"])

        again = client.get(
            f"/api/v1/canteen-reports/{report_id}/baseline-comparison"
        )
        assert again.status_code == 200
        assert again.json() == body
        history = client.get("/api/v1/canteens/canteen-800/reports").json()
        assert len(history) == 1

        published = client.post(f"/api/v1/canteen-reports/{report_id}/publish")
        assert published.status_code == 200, published.text
        assert published.json()["locked"] is True
        locked_compare = client.get(
            f"/api/v1/canteen-reports/{report_id}/baseline-comparison"
        )
        assert locked_compare.status_code == 200
        assert locked_compare.json()["candidate"]["total_cost_cents"] == (
            report["summary"]["total_cost_cents"]
        )
        assert client.get(
            f"/api/v1/canteen-reports/{report_id}"
        ).json()["locked"] is True
        assert len(client.get("/api/v1/canteens/canteen-800/reports").json()) == 1

        unknown = client.get("/api/v1/canteen-reports/nope/baseline-comparison")
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "NOT_FOUND"


def test_default_feasible_mode_and_parameter_mismatch_rejected() -> None:
    with _api() as client:
        report = _generate(client)
        report_id = report["id"]
        assert report["objective_mode"] == "feasible"
        compared = client.get(
            f"/api/v1/canteen-reports/{report_id}/baseline-comparison"
        )
        assert compared.status_code == 200, compared.text
        body = compared.json()
        assert body["candidate"]["objective_mode"] == "feasible"
        assert body["fairness"]["nutrition_equivalent"] is True
        assert any("feasibility mode" in caveat for caveat in body["caveats"])

        recalculated = _recalculate(
            client,
            report_id,
            {"budget": {"total_budget_cny": "360000.00"}},
        )
        assert recalculated["status"] == "ok"
        assert recalculated["parameters"]["total_budget_cny"] == "360000.00"
        rejected = client.get(
            f"/api/v1/canteen-reports/{recalculated['id']}/baseline-comparison"
        )
        assert rejected.status_code == 422, rejected.text
        error = rejected.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert "fixture-identical" in error["message"]
        history = client.get("/api/v1/canteens/canteen-800/reports").json()
        assert len(history) == 2