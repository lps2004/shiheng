from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from shiheng.api.config import Settings
from shiheng.api.main import create_app


@contextmanager
def _api() -> Iterator[tuple[TestClient, Path]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-share-api-", dir=Path("tests")))
    db_path = temp_dir / "api.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=1,
    )
    try:
        with TestClient(create_app(settings)) as client:
            yield client, db_path
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _all_keys(value: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(str(key))
            keys.update(_all_keys(child))
    elif isinstance(value, list):
        for child in value:
            keys.update(_all_keys(child))
    return keys


def _create_plan(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0}
    )
    assert response.status_code == 201, response.text
    plan: dict[str, Any] = response.json()["plan"]
    return plan


def test_share_link_api_lifecycle_and_pii_whitelist() -> None:
    with _api() as (client, db_path):
        plan = _create_plan(client)
        plan_id = plan["id"]

        created_response = client.post(
            f"/api/v1/plans/{plan_id}/share-links", json={}
        )
        assert created_response.status_code == 201, created_response.text
        assert created_response.headers["cache-control"] == "no-store"
        created = created_response.json()
        token = created["token"]
        share_id = created["link"]["id"]
        assert len(token) >= 32
        assert created["public_path"] == f"/api/v1/shared/plans/{token}"
        assert created["link"]["status"] == "active"
        assert created["link"]["revoked_at"] is None
        assert "token_hash" not in created["link"]
        assert token not in str(created["link"])
        created_at = datetime.fromisoformat(created["link"]["created_at"])
        expires_at = datetime.fromisoformat(created["link"]["expires_at"])
        assert (expires_at - created_at).days == 7

        # Only the token digest is persisted; the raw bearer token is not in SQLite.
        with sqlite3.connect(db_path) as connection:
            rows = connection.execute(
                "SELECT id, plan_id, household_id, token_hash FROM plan_share_links"
            ).fetchall()
        assert rows == [
            (
                share_id,
                plan_id,
                "h1",
                hashlib.sha256(token.encode()).hexdigest(),
            )
        ]
        assert token not in str(rows)

        public = client.get(created["public_path"])
        assert public.status_code == 200, public.text
        assert public.headers["cache-control"] == "no-store"
        assert public.headers["referrer-policy"] == "no-referrer"
        assert public.headers["x-content-type-options"] == "nosniff"
        assert public.headers["x-robots-tag"] == "noindex, nofollow"
        view = public.json()
        assert view["schema_version"] == "p1-share-v1"
        assert view["plan_version"] == 1
        assert len(view["days"]) == 7
        assert view["grocery"]
        assert _all_keys(view) == {
            "schema_version",
            "plan_version",
            "currency",
            "total_cost_cny",
            "days",
            "grocery",
            "expires_at",
            "day",
            "items",
            "meal",
            "slot",
            "recipe_name",
            "servings",
            "cost_cny",
            "name",
            "category",
            "purchase_g",
            "pack_count",
            "pack_size_g",
        }
        text = public.text
        for forbidden in (plan_id, share_id, token, "h1", "两口之家", "丈夫", "妻子"):
            assert forbidden not in text
        for forbidden_key in (
            "household_id",
            "household_name",
            "member",
            "members",
            "allergies",
            "allergy",
            "budget",
            "plan_id",
            "share_id",
            "token",
            "token_hash",
        ):
            assert forbidden_key not in _all_keys(view)

        listed = client.get(f"/api/v1/plans/{plan_id}/share-links")
        assert listed.status_code == 200, listed.text
        assert listed.headers["cache-control"] == "no-store"
        assert len(listed.json()) == 1
        assert listed.json()[0]["id"] == share_id
        assert "token" not in listed.json()[0]
        assert token not in listed.text

        # Invalid input and unknown resources are rejected without creating links.
        assert (
            client.post(
                f"/api/v1/plans/{plan_id}/share-links", json={"expires_in_days": 0}
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/v1/plans/{plan_id}/share-links", json={"expires_in_days": 91}
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/v1/plans/{plan_id}/share-links",
                json={"expires_in_days": 7, "household_id": "h1"},
            ).status_code
            == 422
        )
        assert client.post("/api/v1/plans/plan_missing/share-links", json={}).status_code == 404
        assert client.get("/api/v1/plans/plan_missing/share-links").status_code == 404
        assert len(client.get(f"/api/v1/plans/{plan_id}/share-links").json()) == 1

        # Cross-household revoke is rejected and leaves the link usable.
        cross = client.delete(f"/api/v1/households/h2/share-links/{share_id}")
        assert cross.status_code == 404
        assert client.get(created["public_path"]).status_code == 200

        revoked = client.delete(f"/api/v1/households/h1/share-links/{share_id}")
        assert revoked.status_code == 200, revoked.text
        assert revoked.headers["cache-control"] == "no-store"
        assert revoked.json()["status"] == "revoked"
        assert revoked.json()["revoked_at"] is not None
        revoked_at = revoked.json()["revoked_at"]
        again = client.delete(f"/api/v1/households/h1/share-links/{share_id}")
        assert again.status_code == 200
        assert again.json()["revoked_at"] == revoked_at

        gone = client.get(created["public_path"])
        assert gone.status_code == 404
        unknown = client.get("/api/v1/shared/plans/not-a-real-token-xxxxxxxxxxxxxxxx")
        assert unknown.status_code == 404
        assert gone.json() == unknown.json()
        assert client.delete("/api/v1/households/h1/share-links/shr_missing").status_code == 404

        listed_after = client.get(f"/api/v1/plans/{plan_id}/share-links").json()
        assert listed_after[0]["status"] == "revoked"


def test_share_link_api_defaults_and_multiple_links() -> None:
    with _api() as (client, _db_path):
        plan = _create_plan(client)
        plan_id = plan["id"]

        first = client.post(f"/api/v1/plans/{plan_id}/share-links")
        assert first.status_code == 201, first.text
        second = client.post(
            f"/api/v1/plans/{plan_id}/share-links", json={"expires_in_days": 1}
        )
        assert second.status_code == 201, second.text
        first_body = first.json()
        second_body = second.json()
        assert first_body["token"] != second_body["token"]
        assert first_body["link"]["id"] != second_body["link"]["id"]
        first_created = datetime.fromisoformat(first_body["link"]["created_at"])
        first_expires = datetime.fromisoformat(first_body["link"]["expires_at"])
        assert (first_expires - first_created).days == 7
        second_created = datetime.fromisoformat(second_body["link"]["created_at"])
        second_expires = datetime.fromisoformat(second_body["link"]["expires_at"])
        assert (second_expires - second_created).days == 1

        listed = client.get(f"/api/v1/plans/{plan_id}/share-links").json()
        assert {row["id"] for row in listed} == {
            first_body["link"]["id"],
            second_body["link"]["id"],
        }
        assert all("token" not in row for row in listed)
        assert client.get(first_body["public_path"]).status_code == 200
        assert client.get(second_body["public_path"]).status_code == 200