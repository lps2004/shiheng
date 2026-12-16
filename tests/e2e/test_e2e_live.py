"""G8 E2E (live stack): scenarios E2E-01..E2E-07 and E2E-11.

These tests run against a live deployment through the nginx web container
(default ``http://localhost:5174`` -> ``/api`` -> api:8000 -> postgres). They
issue real HTTP requests and assert persisted state through the public API.

Fault-injection and infeasible-fixture scenarios (E2E-08/09/10/12) live in
``test_e2e_faults.py`` because they need an in-process app with a fake LLM or a
perturbed canteen fixture.

Start the stack first::

    docker compose up -d --build
    SHIHENG_E2E_BASE_URL=http://localhost:5174 pytest -m e2e tests/e2e
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

pytestmark = pytest.mark.e2e

BASE_URL = os.getenv("SHIHENG_E2E_BASE_URL", "http://localhost:5174")
HTTP_TIMEOUT_S = 60.0


def _require_live() -> None:
    try:
        response = httpx.get(f"{BASE_URL}/healthz", timeout=3.0)
    except httpx.HTTPError as exc:
        message = f"live stack not reachable at {BASE_URL}: {exc}"
        if os.getenv("SHIHENG_E2E_REQUIRE") == "1":
            pytest.fail(message)
        pytest.skip(message)
    if response.status_code != 200:
        pytest.fail(f"live health check returned {response.status_code}: {response.text}")


@pytest.fixture(scope="module")
def client() -> Iterator[httpx.Client]:
    _require_live()
    with httpx.Client(base_url=BASE_URL, timeout=HTTP_TIMEOUT_S) as http_client:
        yield http_client


@pytest.fixture(scope="module")
def h1_plan(client: httpx.Client) -> dict[str, Any]:
    response = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 5.0}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verified"] is True
    plan: dict[str, Any] = body["plan"]
    return plan


def _history_ids(client: httpx.Client, household_id: str) -> list[str]:
    response = client.get(f"/api/v1/households/{household_id}/plans")
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()]


def _used_recipes(plan: dict[str, Any]) -> set[str]:
    return {
        item["recipe_id"] for day in plan["days"] for item in day["items"]
    }


# E2E-01 ----------------------------------------------------------------


def test_e2e_01_household_to_week_plan(client: httpx.Client, h1_plan: dict[str, Any]) -> None:
    """E2E-01: household + manual constraints -> 7-day plan with complete snapshot."""
    detail = client.get("/api/v1/households/h1")
    assert detail.status_code == 200
    household = detail.json()
    budget_cents = round(household["weekly_budget_cny"] * 100)

    plan = h1_plan
    assert plan["household_id"] == "h1"
    assert len(plan["days"]) == 7
    assert [day["day"] for day in plan["days"]] == [1, 2, 3, 4, 5, 6, 7]
    for day in plan["days"]:
        meals = {item["meal"] for item in day["items"]}
        assert meals == {"breakfast", "lunch", "dinner"}
        for meal in ("breakfast", "lunch", "dinner"):
            slots = {i["slot"] for i in day["items"] if i["meal"] == meal}
            assert slots == {"main", "side", "staple"}
        assert all(item["servings"] > 0 and item["cost_cents"] >= 0 for item in day["items"])

    grocery = plan["grocery"]
    assert grocery is not None
    assert grocery["items"]
    assert grocery["currency"] == "CNY"
    # G2 allows a 3% weekly-budget tolerance.
    assert grocery["total_cost_cents"] <= budget_cents * 1.03 + 1
    assert plan["total_cost_cents"] == grocery["total_cost_cents"]
    assert plan["status"] in ("optimal", "feasible")
    assert plan["version"] == 1

    fetched = client.get(f"/api/v1/plans/{plan['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["plan"]["id"] == plan["id"]


# E2E-02 ----------------------------------------------------------------


def test_e2e_02_invalid_input_rejected_without_side_effects(client: httpx.Client) -> None:
    """E2E-02 (P0 substitute): invalid / ambiguous requests are rejected, no state change.

    P1 natural-language extraction + clarification is not implemented in P0;
    the P0 guarantee is that unknown households, out-of-range limits and
    unknown fields never create a plan.
    """
    before = _history_ids(client, "h1")

    unknown = client.post("/api/v1/plans", json={"household_id": "missing-household"})
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "NOT_FOUND"

    low_limit = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 0.1}
    )
    assert low_limit.status_code == 422

    extra_field = client.post(
        "/api/v1/plans", json={"household_id": "h1", "budget_cny": 1}
    )
    assert extra_field.status_code == 422

    unknown_member = client.post(
        f"/api/v1/plans/{before[0]}/replan",
        json={"add_allergies": {"missing-member": ["milk"]}},
    )
    assert unknown_member.status_code == 422
    assert unknown_member.json()["error"]["code"] == "VALIDATION_ERROR"

    assert _history_ids(client, "h1") == before


# E2E-03 ----------------------------------------------------------------


def test_e2e_03_allergen_exclusion_zero_violations(client: httpx.Client) -> None:
    """E2E-03: h3 (milk + shrimp allergies) plan never uses an allergen recipe."""
    detail = client.get("/api/v1/households/h3")
    assert detail.status_code == 200
    household = detail.json()
    allergies = {a for member in household["members"] for a in member["allergies"]}
    assert {"milk", "shrimp"} <= allergies

    recipes_response = client.get("/api/v1/recipes")
    assert recipes_response.status_code == 200
    recipe_allergens = {
        row["id"]: set(row["allergens"]) for row in recipes_response.json()
    }

    response = client.post(
        "/api/v1/plans", json={"household_id": "h3", "time_limit_s": 8.0}
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    used = _used_recipes(plan)
    assert used
    violations = [
        (recipe_id, allergy)
        for recipe_id in used
        for allergy in recipe_allergens.get(recipe_id, set()) & allergies
    ]
    assert violations == []


# E2E-04 ----------------------------------------------------------------


def test_e2e_04_tight_budget_conflict_without_plan(
    client: httpx.Client, h1_plan: dict[str, Any]
) -> None:
    """E2E-04: infeasible budget returns 409 + violation details, never a plan."""
    before = _history_ids(client, "h1")
    response = client.post(
        f"/api/v1/plans/{h1_plan['id']}/replan",
        json={"budget_cny": 1, "inventory": [], "time_limit_s": 2.0},
    )
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error"]["code"] == "INFEASIBLE"
    violations = body["error"]["details"]["violations"]
    assert isinstance(violations, list)
    assert violations
    assert all("code" in row and "message" in row for row in violations)

    # No new plan was persisted and the base plan is untouched.
    assert _history_ids(client, "h1") == before
    base = client.get(f"/api/v1/plans/{h1_plan['id']}")
    assert base.status_code == 200
    assert base.json()["plan"]["id"] == h1_plan["id"]


# E2E-05 ----------------------------------------------------------------


def test_e2e_05_inventory_fefo_and_expired_lots_ignored(client: httpx.Client) -> None:
    """E2E-05: stock is consumed FEFO, expired lots (expires_in_days=0) are never used."""
    detail = client.get("/api/v1/households/h1")
    assert detail.status_code == 200
    inventory = list(detail.json()["inventory"])
    # Add an already-expired lot on top of the fixture inventory.
    inventory.append({"food_id": "rice", "grams": 300.0, "expires_in_days": 0})

    base = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 5.0}
    )
    assert base.status_code == 201, base.text
    base_plan = base.json()["plan"]

    replanned = client.post(
        f"/api/v1/plans/{base_plan['id']}/replan",
        json={"inventory": inventory, "time_limit_s": 5.0},
    )
    assert replanned.status_code == 201, replanned.text
    plan = replanned.json()["plan"]
    assert plan["version"] == base_plan["version"] + 1
    assert plan["parent_plan_id"] == base_plan["id"]

    grocery = plan["grocery"]
    assert grocery is not None
    used_lots = 0
    for item in grocery["items"]:
        uses = item["inventory_uses"]
        assert all(use["grams"] > 0 for use in uses)
        assert all(use["expires_in_days"] >= 1 for use in uses), item["food_id"]
        # FEFO: lots are consumed in ascending shelf-life order.
        expiries = [use["expires_in_days"] for use in uses]
        assert expiries == sorted(expiries), item["food_id"]
        assert abs(sum(use["grams"] for use in uses) - item["stock_used_g"]) < 0.05
        used_lots += len(uses)
        # stock + purchase covers the requirement on the shared 0.1g grid.
        assert abs(item["stock_used_g"] + item["purchase_g"] - item["required_g"]) < 0.15
        assert item["purchase_g"] == pytest.approx(
            item["pack_count"] * item["pack_size_g"], abs=0.11
        )
        assert item["cost_cents"] == item["pack_count"] * item["pack_price_cents"]
        assert item["waste_g"] == pytest.approx(
            max(item["purchase_g"] - (item["required_g"] - item["stock_used_g"]), 0.0),
            abs=0.15,
        )
    assert used_lots > 0


# E2E-06 ----------------------------------------------------------------


def test_e2e_06_replan_creates_new_version_and_keeps_old_plan(
    client: httpx.Client, h1_plan: dict[str, Any]
) -> None:
    """E2E-06: changing constraints creates a new version; the old plan stays intact."""
    base_snapshot = client.get(f"/api/v1/plans/{h1_plan['id']}")
    assert base_snapshot.status_code == 200
    base_items = {
        (day["day"], item["meal"], item["slot"], item["recipe_id"])
        for day in h1_plan["days"]
        for item in day["items"]
    }

    before = _history_ids(client, "h1")
    response = client.post(
        f"/api/v1/plans/{h1_plan['id']}/replan",
        json={"budget_cny": 600, "inventory": [], "time_limit_s": 8.0},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verified"] is True
    plan = body["plan"]
    assert plan["id"] != h1_plan["id"]
    assert plan["version"] == h1_plan["version"] + 1
    assert plan["parent_plan_id"] == h1_plan["id"]
    assert plan["grocery"]["total_cost_cents"] > 0
    assert plan["grocery"]["total_cost_cents"] <= 600 * 100 * 1.03 + 1

    new_items = {
        (day["day"], item["meal"], item["slot"], item["recipe_id"])
        for day in plan["days"]
        for item in day["items"]
    }
    assert new_items != base_items
    for day in plan["days"]:
        assert {item["meal"] for item in day["items"]} == {
            "breakfast",
            "lunch",
            "dinner",
        }

    history = _history_ids(client, "h1")
    assert len(history) == len(before) + 1
    assert plan["id"] in history and h1_plan["id"] in history

    # Old plan is still retrievable and unchanged (append-only versions).
    again = client.get(f"/api/v1/plans/{h1_plan['id']}")
    assert again.status_code == 200
    assert again.json()["plan"] == base_snapshot.json()["plan"]


# E2E-07 ----------------------------------------------------------------


def test_e2e_07_add_allergy_replan_has_zero_milk_recipes(
    client: httpx.Client, h1_plan: dict[str, Any]
) -> None:
    """E2E-07: adding a milk allergy re-plans into a new version with no milk recipe."""
    before = _history_ids(client, "h1")
    response = client.post(
        f"/api/v1/plans/{h1_plan['id']}/replan",
        json={
            "add_allergies": {"h1-m1": ["milk"], "h1-m2": ["milk"]},
            "time_limit_s": 5.0,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verified"] is True
    plan = body["plan"]
    assert plan["version"] == h1_plan["version"] + 1
    assert plan["parent_plan_id"] == h1_plan["id"]

    recipes = {
        row["id"]: set(row["allergens"])
        for row in client.get("/api/v1/recipes").json()
    }
    used = _used_recipes(plan)
    assert used
    assert not [rid for rid in used if "milk" in recipes.get(rid, set())]
    assert len(_history_ids(client, "h1")) == len(before) + 1


# E2E-11 ----------------------------------------------------------------


def test_e2e_11_canteen_async_report_task(client: httpx.Client) -> None:
    """E2E-11: async canteen report -> task states -> consistent 28-day report."""
    started = client.post("/api/v1/canteens/canteen-800/reports")
    assert started.status_code == 202, started.text
    task = started.json()
    assert task["canteen_id"] == "canteen-800"
    assert task["status"] in ("queued", "running", "succeeded")
    task_id = task["id"]

    deadline = time.time() + 120.0
    current = task
    while time.time() < deadline:
        polled = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert polled.status_code == 200, polled.text
        current = polled.json()
        if current["status"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(0.25)
    assert current["status"] == "succeeded", current
    assert current["report_id"]
    assert current["started_at"] and current["finished_at"]

    report_response = client.get(f"/api/v1/canteen-reports/{current['report_id']}")
    assert report_response.status_code == 200, report_response.text
    report = report_response.json()
    assert report["status"] == "ok"
    assert report["consistent"] is True
    assert report["violations"] == []
    assert len(report["menu"]) == 28
    assert len(report["nutrition_checks"]) == 756
    assert all(check["passed"] for check in report["nutrition_checks"])
    assert len(report["capacity"]) == 84
    assert report["packaging"]
    assert report["synthetic"] is True
    summary = report["summary"]
    assert summary["nutrition_passed"] == 756
    assert summary["total_cost_cents"] <= summary["total_budget_cents"]

    history = client.get("/api/v1/canteens/canteen-800/reports")
    assert history.status_code == 200
    assert any(row["id"] == report["id"] for row in history.json())

    # Task state machine: a succeeded task is not retryable; unknown ids -> 404.
    retry = client.post(f"/api/v1/canteen-tasks/{task_id}/retry")
    assert retry.status_code == 422
    assert retry.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.get("/api/v1/canteen-tasks/ctask-missing").status_code == 404
    assert client.post("/api/v1/canteen-tasks/ctask-missing/cancel").status_code == 404