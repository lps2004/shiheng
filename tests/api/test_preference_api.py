from __future__ import annotations

import shutil
import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shiheng.api.config import Settings
from shiheng.api.main import create_app


@contextmanager
def _client(unit_cents: int = 5000) -> Iterator[TestClient]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-pref-api-", dir=Path("tests")))
    settings = Settings(
        database_url=f"sqlite:///{temp_dir / 'api.db'}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=1,
        preference_unit_cents=unit_cents,
    )
    try:
        with TestClient(create_app(settings)) as client:
            yield client
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with _client() as test_client:
        yield test_client


def _plan_recipe_counts(plan: dict[str, object]) -> Counter[str]:
    days = plan["days"]
    assert isinstance(days, list)
    return Counter(
        str(item["recipe_id"])
        for day in days
        for item in day["items"]  # type: ignore[index]
    )


def test_preference_profile_is_visible_and_empty_by_default(client: TestClient) -> None:
    profile = client.get("/api/v1/households/h1/preference-profile")
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["household_id"] == "h1"
    assert body["schema_version"] == "p1-pref-v1"
    assert body["revision"] == 0
    assert body["recipe_weights"] == {}
    assert body["total_events"] == 0
    assert body["source"] == "explicit_feedback"
    assert body["sensitive_inference"] is False
    assert body["signal_weights"] == {
        "like": 1.0,
        "dislike": -1.0,
        "too_troublesome": -0.5,
    }
    assert client.get("/api/v1/households/h1/feedback").json() == []
    assert client.get("/api/v1/households/h404/preference-profile").status_code == 404


def test_feedback_request_validation_is_explicit_only(client: TestClient) -> None:
    bad_signal = client.post(
        "/api/v1/households/h1/feedback",
        json={"recipe_id": "tomato_egg", "signal": "hate"},
    )
    assert bad_signal.status_code == 422
    free_text = client.post(
        "/api/v1/households/h1/feedback",
        json={
            "recipe_id": "tomato_egg",
            "signal": "like",
            "note": "可能乳糖不耐",
        },
    )
    assert free_text.status_code == 422
    unknown_recipe = client.post(
        "/api/v1/households/h1/feedback",
        json={"recipe_id": "not_a_recipe", "signal": "like"},
    )
    assert unknown_recipe.status_code == 404
    assert client.get("/api/v1/households/h1/feedback").json() == []


def test_feedback_changes_next_week_order_and_stays_verified(client: TestClient) -> None:
    baseline_response = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0}
    )
    assert baseline_response.status_code == 201, baseline_response.text
    baseline = baseline_response.json()["plan"]
    assert baseline["preference_revision"] is None
    top_recipe, top_count = _plan_recipe_counts(baseline).most_common(1)[0]

    first = client.post(
        "/api/v1/households/h1/feedback",
        json={"recipe_id": top_recipe, "signal": "like"},
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["event"]["weight"] == 1.0
    assert first_body["profile"]["revision"] == 1
    assert first_body["profile"]["recipe_weights"] == {top_recipe: 1.0}

    second = client.post(
        "/api/v1/households/h1/feedback",
        json={"recipe_id": top_recipe, "signal": "dislike"},
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["profile"]["revision"] == 2
    assert second_body["profile"]["recipe_weights"] == {top_recipe: -1.0}
    assert second_body["profile"]["signal_counts"] == {
        "like": 1,
        "dislike": 1,
        "too_troublesome": 0,
    }
    assert second_body["profile"]["total_events"] == 2
    second_event_id = second_body["event"]["id"]

    events = client.get("/api/v1/households/h1/feedback").json()
    assert [row["id"] for row in events] == [second_event_id, first_body["event"]["id"]]

    ranked_response = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0}
    )
    assert ranked_response.status_code == 201, ranked_response.text
    ranked_body = ranked_response.json()
    assert ranked_body["verified"] is True
    ranked = ranked_body["plan"]
    assert ranked["preference_revision"] == 2
    assert _plan_recipe_counts(ranked)[top_recipe] < top_count
    assert ranked["grocery"]["total_cost_cents"] <= ranked["grocery"]["budget_cents"] * 103 // 100

    # h2 cannot delete h1's event; no side effect on h1.
    cross = client.delete(f"/api/v1/households/h2/feedback/{second_event_id}")
    assert cross.status_code == 404
    assert len(client.get("/api/v1/households/h1/feedback").json()) == 2

    deleted = client.delete(f"/api/v1/households/h1/feedback/{second_event_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["revision"] == 3
    assert deleted.json()["recipe_weights"] == {top_recipe: 1.0}
    assert len(client.get("/api/v1/households/h1/feedback").json()) == 1
    assert (
        client.delete(f"/api/v1/households/h1/feedback/{second_event_id}").status_code
        == 404
    )

    cleared = client.delete("/api/v1/households/h1/preference-profile")
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["revision"] == 0
    assert cleared.json()["recipe_weights"] == {}
    assert cleared.json()["total_events"] == 0
    assert client.get("/api/v1/households/h1/feedback").json() == []

    after_clear = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0}
    )
    assert after_clear.status_code == 201, after_clear.text
    assert after_clear.json()["plan"]["preference_revision"] is None