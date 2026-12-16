"""G15 read-only plan share-link evidence on the built-in fixture.

What is verified through the real HTTP app + SQLite database (and, for the
time-travel expiry case, the real service + repository with an injected clock):

1. Creating a share link returns the raw token once; SQLite stores only its
   SHA-256 digest and the link/list responses never echo token or hash.
2. The public projection resolves recipe names and is restricted to a field
   whitelist; household/member names, ids, allergies, budget and token material
   do not appear in the public payload.
3. Revocation by the owning household makes the link unavailable immediately;
   cross-household revocation is rejected and leaves the link active; revoked
   and unknown tokens return the exact same error body.
4. Expiry (at the expiry instant) makes the link unavailable and its list
   status becomes ``expired``.
5. Security headers on public/create responses: no-store, no-referrer, nosniff,
   noindex/nofollow.

This is a synthetic fixture/security probe, not a real-user share analytics run.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.application.share_service import PlanShareService
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.share_link_repository import SqlAlchemyShareLinkRepository
from shiheng.planning.solver import plan_week
from shiheng.shared.errors import NotFoundError

EVAL_VERSION = "p1-share-eval-v1"
SCENARIO_FIELDS = ("scenario", "expected", "observed", "passed", "detail")
ALLOWED_TOP_LEVEL = {
    "schema_version",
    "plan_version",
    "currency",
    "total_cost_cny",
    "days",
    "grocery",
    "expires_at",
}
ALLOWED_ALL_KEYS = ALLOWED_TOP_LEVEL | {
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
FORBIDDEN_KEYS = {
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
}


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


@contextmanager
def _api() -> Iterator[tuple[TestClient, Path]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g15-"))
    db_path = temp_dir / "api.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        auto_create_tables=True,
        default_time_limit_s=3.0,
        solver_workers=1,
    )
    with TestClient(create_app(settings)) as client:
        yield client, db_path
    shutil.rmtree(temp_dir, ignore_errors=True)


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []

    def add(scenario: str, expected: str, observed: Any, passed: bool, detail: str = "") -> None:
        rows.append(
            {
                "scenario": scenario,
                "expected": expected,
                "observed": observed,
                "passed": bool(passed),
                "detail": detail,
            }
        )

    catalog = Catalog.from_dir(default_fixture_dir())
    with _api() as (client, db_path):
        plan_response = client.post(
            "/api/v1/plans", json={"household_id": "h1", "time_limit_s": 3.0}
        )
        plan = plan_response.json()["plan"]
        plan_id = plan["id"]

        created_response = client.post(f"/api/v1/plans/{plan_id}/share-links", json={})
        created = created_response.json()
        token = created["token"]
        share_id = created["link"]["id"]

        add(
            "default_ttl_and_active_status",
            "status=active, ttl_days=7",
            f"status={created['link']['status']}, ttl_days="
            f"{(datetime.fromisoformat(created['link']['expires_at']) - datetime.fromisoformat(created['link']['created_at'])).days}",
            created_response.status_code == 201
            and created["link"]["status"] == "active"
            and (
                datetime.fromisoformat(created["link"]["expires_at"])
                - datetime.fromisoformat(created["link"]["created_at"])
            ).days
            == 7,
        )

        with sqlite3.connect(db_path) as connection:
            db_rows = connection.execute(
                "SELECT token_hash FROM plan_share_links WHERE id = ?", (share_id,)
            ).fetchall()
        stored_hash = str(db_rows[0][0]) if db_rows else ""
        expected_hash = hashlib.sha256(token.encode()).hexdigest()
        add(
            "token_storage_is_hash_only",
            "single stored digest equals sha256(token); raw token absent from DB",
            f"rows={len(db_rows)}, hash_matches={stored_hash == expected_hash}, "
            f"raw_token_in_db={token in str(db_rows)}",
            len(db_rows) == 1 and stored_hash == expected_hash and token not in str(db_rows),
        )
        add(
            "token_not_in_link_or_list",
            "creation link metadata and plan link list omit raw token/hash",
            f"token_in_created_link={token in json.dumps(created['link'])}, "
            f"token_hash_in_created_link={'token_hash' in created['link']}",
            token not in json.dumps(created["link"])
            and "token_hash" not in created["link"]
            and token not in client.get(f"/api/v1/plans/{plan_id}/share-links").text,
        )

        public = client.get(created["public_path"])
        view = public.json()
        forbidden_values = [
            plan_id,
            share_id,
            token,
            stored_hash,
            "h1",
            "两口之家",
            "丈夫",
            "妻子",
        ]
        values_found = [value for value in forbidden_values if value and value in public.text]
        keys_found = sorted(_all_keys(view) & FORBIDDEN_KEYS)
        add(
            "public_whitelist_no_pii",
            "resolved recipe names, 7 days, allowed keys only, 0 PII values/forbidden keys",
            f"status={public.status_code}, days={len(view.get('days', []))}, "
            f"keys_outside_whitelist={sorted(_all_keys(view) - ALLOWED_ALL_KEYS)}, "
            f"forbidden_keys={keys_found}, pii_values_found={len(values_found)}",
            public.status_code == 200
            and view.get("schema_version") == "p1-share-v1"
            and len(view.get("days", [])) == 7
            and bool(view.get("grocery"))
            and not (_all_keys(view) - ALLOWED_ALL_KEYS)
            and not keys_found
            and not values_found,
        )

        headers = public.headers
        headers_ok = (
            created_response.headers.get("cache-control") == "no-store"
            and headers.get("cache-control") == "no-store"
            and headers.get("referrer-policy") == "no-referrer"
            and headers.get("x-content-type-options") == "nosniff"
            and headers.get("x-robots-tag") == "noindex, nofollow"
        )
        add(
            "public_response_headers",
            "no-store + no-referrer + nosniff + noindex",
            f"cache-control={headers.get('cache-control')}, "
            f"referrer-policy={headers.get('referrer-policy')}, "
            f"nosniff={headers.get('x-content-type-options')}, "
            f"robots={headers.get('x-robots-tag')}",
            headers_ok,
        )

        cross = client.delete(f"/api/v1/households/h2/share-links/{share_id}")
        still_active = client.get(created["public_path"]).status_code == 200
        add(
            "cross_household_revoke_rejected",
            "404 and link remains active",
            f"revoke_status={cross.status_code}, public_status_after="
            f"{client.get(created['public_path']).status_code}",
            cross.status_code == 404 and still_active,
        )

        revoked = client.delete(f"/api/v1/households/h1/share-links/{share_id}")
        gone = client.get(created["public_path"])
        unknown = client.get("/api/v1/shared/plans/not-a-real-token-xxxxxxxxxxxxxxxx")
        add(
            "revoked_link_denied_uniformly",
            "revoke=200 revoked, public=404 equal to unknown token 404",
            f"revoke_status={revoked.status_code}, revoke_state={revoked.json().get('status')}, "
            f"revoked_public={gone.status_code}, unknown_public={unknown.status_code}, "
            f"same_body={gone.json() == unknown.json()}",
            revoked.status_code == 200
            and revoked.json().get("status") == "revoked"
            and gone.status_code == 404
            and unknown.status_code == 404
            and gone.json() == unknown.json(),
        )

    # Expiry is verified through the real service/repository with an injected clock.
    expiry_dir = Path(tempfile.mkdtemp(prefix="shiheng-g15-exp-"))
    try:
        db = Database(f"sqlite:///{expiry_dir / 'expiry.db'}")
        db.create_all()
        try:
            t0 = datetime(2026, 12, 16, 0, 0, tzinfo=UTC)
            plan_repository = SqlAlchemyPlanRepository(db)
            fresh_plan = plan_week(catalog, "h1", time_limit_s=4.0, workers=1)
            plan_repository.add(fresh_plan)
            expiry_plan_id = fresh_plan.id
            clock_t0 = t0

            def _clock() -> datetime:
                return clock_t0

            token_value = "g15-expiry-token-xxxxxxxxxxxxxxxxxxxxxxxx"
            expiry_service = PlanShareService(
                catalog,
                plan_repository,
                SqlAlchemyShareLinkRepository(db),
                token_factory=lambda: token_value,
                share_id_factory=lambda: "shr_g15_expiry",
                clock=_clock,
            )
            created_expiring = expiry_service.create(expiry_plan_id, expires_in_days=1)
            active_view = expiry_service.resolve_public(token_value)
            clock_t0 = t0 + timedelta(days=1)
            expired_denied = False
            expired_message = ""
            try:
                expiry_service.resolve_public(token_value)
            except NotFoundError as error:
                expired_denied = True
                expired_message = error.message
            listed_status = expiry_service.list_for_plan(expiry_plan_id)[0].status
            add(
                "expired_link_denied_at_expiry_instant",
                "active before expiry; denied at expiry instant; list status=expired",
                f"before_status={created_expiring.link.status}, active_view_days={len(active_view.days)}, "
                f"expired_denied={expired_denied}, list_status={listed_status}, "
                f"message={expired_message!r}",
                created_expiring.link.status == "active"
                and len(active_view.days) == 7
                and expired_denied
                and listed_status == "expired",
            )
        finally:
            db.dispose()
    finally:
        shutil.rmtree(expiry_dir, ignore_errors=True)

    passed = sum(1 for row in rows if row["passed"])
    # Compute metrics directly from evidence rows to avoid stale derived flags.
    by_scenario = {row["scenario"]: row for row in rows}
    metrics = {
        "scenarios_total": len(rows),
        "scenarios_passed": passed,
        "all_passed": passed == len(rows),
        "token_returned_once_and_hashed": by_scenario["token_storage_is_hash_only"]["passed"]
        and by_scenario["token_not_in_link_or_list"]["passed"],
        "active_link_resolves": by_scenario["default_ttl_and_active_status"]["passed"],
        "revoked_link_denied": by_scenario["revoked_link_denied_uniformly"]["passed"],
        "expired_link_denied": by_scenario["expired_link_denied_at_expiry_instant"]["passed"],
        "cross_household_revoke_rejected": by_scenario[
            "cross_household_revoke_rejected"
        ]["passed"],
        "public_projection_no_pii": by_scenario["public_whitelist_no_pii"]["passed"],
        "public_security_headers_ok": by_scenario["public_response_headers"]["passed"],
    }
    summary: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "fixture": "built-in catalog h1 one-week plan via real FastAPI app + SQLite",
        "schema_version": "p1-share-v1",
        "metrics": metrics,
        "limitations": [
            "Synthetic fixture security probe; not real household usage or sharing analytics.",
            "No user authentication/accounts exist in this project; creating/revoking links is scoped by plan/household id like the existing API, while the bearer token is the public secret.",
            "Expiry is verified through the real service/repository with an injected clock; HTTP evidence covers active, revoked, and unknown tokens.",
            "Share tokens are carried in the URL path by design; production access-log redaction/reverse-proxy handling is not exercised here.",
        ],
    }
    return summary, rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SCENARIO_FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in SCENARIO_FIELDS})


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g15"))
    args = parser.parse_args(argv)

    summary, rows = run_evaluation()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    cases_path = out_dir / "scenarios.csv"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _write_csv(cases_path, rows)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "command": f"python -m shiheng.evaluation.g15_share_eval --out-dir {out_dir.as_posix()}",
        "files": {
            summary_path.name: {
                "sha256": _sha256(summary_path),
                "bytes": summary_path.stat().st_size,
            },
            cases_path.name: {
                "sha256": _sha256(cases_path),
                "bytes": cases_path.stat().st_size,
            },
        },
        "notes": [
            "Deterministic local fixture probe: no LLM or embedding model calls.",
            "Raw share tokens are never written to the report files.",
            "summary.json and scenarios.csv are the evidence; manifest records their hashes.",
        ],
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())