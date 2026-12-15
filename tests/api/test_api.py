from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shiheng.ai.fake import FakeLLMClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app


@pytest.fixture()
def client() -> TestClient:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-api-", dir=Path("tests")))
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


@pytest.fixture()
def ai_client() -> TestClient:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-ai-api-", dir=Path("tests")))
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'api.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=8,
    )
    critique = json.dumps(
        {
            "summary": "整体可执行。",
            "issues": [],
            "confidence": 0.7,
        },
        ensure_ascii=False,
    )
    fake = FakeLLMClient([critique])
    try:
        with TestClient(create_app(settings, llm=fake)) as test_client:
            yield test_client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_health_and_households(client: TestClient) -> None:
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "ok"}

    households = client.get("/api/v1/households")
    assert households.status_code == 200
    assert [row["id"] for row in households.json()] == ["h1", "h2", "h3"]

    detail = client.get("/api/v1/households/h1")
    assert detail.status_code == 200
    assert detail.json()["weekly_budget_cny"] == 500.0
    assert len(detail.json()["members"]) == 2

    recipes = client.get("/api/v1/recipes")
    assert recipes.status_code == 200
    assert len(recipes.json()) == 22
    assert recipes.json()[0]["name"]
    assert recipes.json()[0]["allergens"] == sorted(recipes.json()[0]["allergens"])


def test_generate_plan_persists_and_is_fetchable(client: TestClient) -> None:
    response = client.post("/api/v1/plans", json={"household_id": "h1"})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verified"] is True
    plan = body["plan"]
    assert plan["household_id"] == "h1"
    assert len(plan["days"]) == 7
    assert plan["version"] == 1

    fetched = client.get(f"/api/v1/plans/{plan['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["plan"]["id"] == plan["id"]

    history = client.get("/api/v1/households/h1/plans")
    assert history.status_code == 200
    assert any(row["id"] == plan["id"] for row in history.json())


def test_replan_creates_next_version_and_keeps_frozen_day(client: TestClient) -> None:
    base_response = client.post(
        "/api/v1/plans",
        json={"household_id": "h1", "time_limit_s": 3.0},
    )
    assert base_response.status_code == 201, base_response.text
    base = base_response.json()["plan"]

    replanned_response = client.post(
        f"/api/v1/plans/{base['id']}/replan",
        json={"budget_cny": 450, "freeze_days": [1], "time_limit_s": 3.0},
    )
    assert replanned_response.status_code == 201, replanned_response.text
    replanned = replanned_response.json()["plan"]
    assert replanned["version"] == 2
    assert replanned["parent_plan_id"] == base["id"]
    assert [item["recipe_id"] for item in replanned["days"][0]["items"]] == [
        item["recipe_id"] for item in base["days"][0]["items"]
    ]
    assert replanned["id"] != base["id"]


def test_unknown_household_and_plan_return_404(client: TestClient) -> None:
    household = client.post("/api/v1/plans", json={"household_id": "missing"})
    assert household.status_code == 404
    assert household.json()["error"]["code"] == "NOT_FOUND"

    plan = client.get("/api/v1/plans/plan-missing")
    assert plan.status_code == 404
    assert plan.json()["error"]["code"] == "NOT_FOUND"


def test_replan_validation_and_infeasible_paths(client: TestClient) -> None:
    base_response = client.post(
        "/api/v1/plans",
        json={"household_id": "h1", "time_limit_s": 3.0},
    )
    assert base_response.status_code == 201, base_response.text
    base_id = base_response.json()["plan"]["id"]

    unknown_member = client.post(
        f"/api/v1/plans/{base_id}/replan",
        json={"add_allergies": {"missing-member": ["milk"]}},
    )
    assert unknown_member.status_code == 422
    assert unknown_member.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_freeze = client.post(
        f"/api/v1/plans/{base_id}/replan",
        json={"freeze_days": [8]},
    )
    assert bad_freeze.status_code == 422
    assert bad_freeze.json()["error"]["code"] == "VALIDATION_ERROR"

    infeasible = client.post(
        f"/api/v1/plans/{base_id}/replan",
        json={"budget_cny": 1, "inventory": [], "time_limit_s": 2.0},
    )
    assert infeasible.status_code == 409
    assert infeasible.json()["error"]["code"] == "INFEASIBLE"


def test_ai_critique_and_trace_endpoints(ai_client: TestClient) -> None:
    base_response = ai_client.post(
        "/api/v1/plans",
        json={"household_id": "h1", "time_limit_s": 3.0},
    )
    assert base_response.status_code == 201, base_response.text
    plan_id = base_response.json()["plan"]["id"]

    critique = ai_client.post(f"/api/v1/plans/{plan_id}/critique")
    assert critique.status_code == 200, critique.text
    body = critique.json()
    assert body["meta"]["source"] == "llm"
    assert body["critique"]["summary"] == "整体可执行。"

    runs = ai_client.get(f"/api/v1/plans/{plan_id}/ai-runs")
    assert runs.status_code == 200
    assert len(runs.json()) == 1
    assert runs.json()[0]["kind"] == "critique"