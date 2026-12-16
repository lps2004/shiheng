"""G8 E2E (fault injection): scenarios E2E-08, E2E-09, E2E-10 and E2E-12.

These scenarios need deterministic failure modes (LLM unavailable, ungrounded
LLM output) or a perturbed canteen fixture (infeasible budget), so they boot
the FastAPI app in-process with a FastAPI TestClient instead of hitting the
live compose stack. They still exercise the full HTTP -> service -> CP-SAT ->
verifier -> persistence path.

P1 deviations (documented, not hidden):
- E2E-08 replaces "LLM timeout -> template explanation" with "LLM unavailable ->
  template explanation"; both map to ``fallback_reason=llm_unavailable``.
- E2E-09 covers "improvement cannot converge -> original plan kept" via an
  unavailable LLM; the infeasible-proposal fallback path is covered by unit /
  integration tests (``tests/integration/test_ai_insights.py``).
- E2E-10: P1 RAG ("evidence insufficient -> refuse") is not implemented in P0.
  The P0-equivalent guard is enforced: an LLM explanation containing a number
  that is not grounded in plan facts is rejected and replaced by a template.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from shiheng.ai.fake import FakeLLMClient
from shiheng.ai.ports import LLMResponse
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.catalog.repository import default_fixture_dir
from shiheng.shared.errors import AIUnavailableError

pytestmark = pytest.mark.e2e


class UnavailableLLM:
    """LLM client that always fails as if the model endpoint timed out."""

    provider = "unavailable"
    model = "unavailable"

    def complete(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> LLMResponse:
        raise AIUnavailableError("simulated timeout")


def _temp_dir(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix, dir=Path("tests")))


@pytest.fixture()
def unavailable_client() -> Iterator[TestClient]:
    temp_dir = _temp_dir("shiheng-e2e-faults-")
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'e2e.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=8,
    )
    try:
        with TestClient(create_app(settings, llm=UnavailableLLM())) as client:
            yield client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture()
def ungrounded_client() -> Iterator[TestClient]:
    temp_dir = _temp_dir("shiheng-e2e-ungrounded-")
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'e2e.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=8,
    )
    fake = FakeLLMClient(['{"text":"这份计划蛋白质 60g，非常健康。"}'])
    try:
        with TestClient(create_app(settings, llm=fake)) as client:
            yield client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture()
def infeasible_canteen_client() -> Iterator[TestClient]:
    temp_dir = _temp_dir("shiheng-e2e-canteen-")
    canteen_dir = temp_dir / "canteen"
    shutil.copytree(Path(__file__).resolve().parents[2] / "data" / "canteen", canteen_dir)
    canteen_path = canteen_dir / "canteen.json"
    canteen = json.loads(canteen_path.read_text(encoding="utf-8"))
    canteen["budget_per_meal_cny"] = {
        meal: "0.01" for meal in canteen["budget_per_meal_cny"]
    }
    canteen_path.write_text(json.dumps(canteen, ensure_ascii=False, indent=2), encoding="utf-8")

    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'e2e.db'}",
        catalog_dir=default_fixture_dir(),
        canteen_dir=canteen_dir,
        auto_create_tables=True,
        default_time_limit_s=5.0,
        solver_workers=8,
    )
    try:
        with TestClient(create_app(settings)) as client:
            yield client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _h1_plan(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0})
    assert response.status_code == 201, response.text
    plan: dict[str, Any] = response.json()["plan"]
    return plan


def _wait_task(client: TestClient, task_id: str, timeout: float = 120.0) -> dict[str, Any]:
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


# E2E-08 ----------------------------------------------------------------


def test_e2e_08_llm_timeout_falls_back_to_template_explanation(
    unavailable_client: TestClient,
) -> None:
    """E2E-08: LLM unavailable -> template explanation, plan unchanged, trace recorded."""
    client = unavailable_client
    plan = _h1_plan(client)
    before = client.get(f"/api/v1/plans/{plan['id']}")
    assert before.status_code == 200

    response = client.post(f"/api/v1/plans/{plan['id']}/explanation")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["source"] == "fallback"
    assert body["meta"]["fallback_reason"] == "llm_unavailable"
    assert isinstance(body["text"], str) and body["text"].strip()

    after = client.get(f"/api/v1/plans/{plan['id']}")
    assert after.status_code == 200
    assert after.json()["plan"] == before.json()["plan"]

    runs = client.get(f"/api/v1/plans/{plan['id']}/ai-runs")
    assert runs.status_code == 200
    rows = runs.json()
    assert len(rows) == 1
    assert rows[0]["kind"] == "explanation"
    assert rows[0]["source"] == "fallback"
    assert rows[0]["fallback_reason"] == "llm_unavailable"


# E2E-09 ----------------------------------------------------------------


def test_e2e_09_improve_not_converging_keeps_original_plan(
    unavailable_client: TestClient,
) -> None:
    """E2E-09: when improvement cannot be produced, keep the original plan untouched."""
    client = unavailable_client
    plan = _h1_plan(client)
    history_before = client.get("/api/v1/households/h1/plans")
    assert history_before.status_code == 200
    count_before = len(history_before.json())

    response = client.post(f"/api/v1/plans/{plan['id']}/improve")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["applied"] is False
    assert body["new_plan_id"] is None
    assert body["changed_items"] == 0
    assert body["reason"]
    assert body["meta"]["source"] == "fallback"
    assert body["meta"]["fallback_reason"] == "llm_unavailable"

    history_after = client.get("/api/v1/households/h1/plans")
    assert history_after.status_code == 200
    assert len(history_after.json()) == count_before
    fetched = client.get(f"/api/v1/plans/{plan['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["plan"]["version"] == plan["version"]


# E2E-10 ----------------------------------------------------------------


def test_e2e_10_ungrounded_ai_number_rejected_and_falls_back(
    ungrounded_client: TestClient,
) -> None:
    """E2E-10 (P0 guard): LLM text with an ungrounded number is rejected, never shown."""
    client = ungrounded_client
    plan = _h1_plan(client)

    response = client.post(f"/api/v1/plans/{plan['id']}/explanation")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["source"] == "fallback"
    assert body["meta"]["fallback_reason"] == "invalid_llm_output"
    assert "60g" not in body["text"]
    assert isinstance(body["text"], str) and body["text"].strip()

    runs = client.get(f"/api/v1/plans/{plan['id']}/ai-runs")
    assert runs.status_code == 200
    rows = runs.json()
    assert rows[0]["kind"] == "explanation"
    assert rows[0]["source"] == "fallback"
    assert rows[0]["fallback_reason"] == "invalid_llm_output"


# E2E-12 ----------------------------------------------------------------


def test_e2e_12_canteen_infeasible_returns_conflict_not_menu(
    infeasible_canteen_client: TestClient,
) -> None:
    """E2E-12: infeasible canteen returns conflict diagnosis with no menu."""
    client = infeasible_canteen_client
    started = client.post("/api/v1/canteens/canteen-800/reports")
    assert started.status_code == 202, started.text
    task = started.json()
    done = _wait_task(client, task["id"])
    assert done["status"] == "succeeded", done
    assert done["report_id"]

    report_response = client.get(f"/api/v1/canteen-reports/{done['report_id']}")
    assert report_response.status_code == 200, report_response.text
    report = report_response.json()
    assert report["status"] == "infeasible"
    assert report["consistent"] is False
    assert report["summary"] is None
    assert report["menu"] == []
    assert report["nutrition_checks"] == []
    assert report["capacity"] == []
    assert report["packaging"] == []
    assert report["violations"], "the solver violation must be recorded"
    assert report["violations"][0]["code"] == "HARD_CONSTRAINTS_INFEASIBLE"
    diagnosis = report["conflict_diagnosis"]
    assert diagnosis is not None
    assert diagnosis["solver_status"] == "infeasible"
    assert "cost" in diagnosis["conflict_groups"]
    assert len(diagnosis["probes"]) == 6

    history = client.get("/api/v1/canteens/canteen-800/reports")
    assert history.status_code == 200
    rows = history.json()
    assert any(row["id"] == report["id"] and row["status"] == "infeasible" for row in rows)