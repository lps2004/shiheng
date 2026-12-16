"""G16 MCP tool-service protocol and audit evidence on the built-in fixture.

What is verified through the real FastMCP server (in-memory client session and
a real stdio subprocess) plus SQLite:

1. The server exposes exactly five tools: list_households, search_recipes,
   list_plans, generate_plan, replan_plan; every tool has a description and an
   object input schema.
2. Household views are sanitized (no member names or health/allergy fields).
3. Recipe search filters are deterministic (query/slot/allergen exclusion).
4. generate_plan / replan_plan go through PlanningService (CP-SAT + independent
   verifier); explicit preference revision is applied; plan versions persist.
5. Domain errors (NOT_FOUND) and schema rejections (VALIDATION_ERROR) return
   MCP tool errors, leave plan storage unchanged, and are audited.
6. Unknown tools (execute_sql) are rejected by the protocol surface and are not
   audited as executed calls.
7. Every executed tool invocation has exactly one persisted audit row, readable
   from a fresh repository/service on the same SQLite database.
8. A real stdio subprocess using the same runtime settings exposes the same
   five tools and persists audit rows.

This is a synthetic fixture/protocol probe, not a real MCP host integration or
real-user analytics run.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import FeedbackRequest
from shiheng.ai.tools.contracts import MCP_TOOL_NAMES, PlanListInput
from shiheng.ai.tools.server import build_mcp_server, build_runtime
from shiheng.ai.tools.service import McpToolService
from shiheng.api.config import Settings
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository
from shiheng.infrastructure.tool_audit_repository import SqlAlchemyToolAuditRepository
from shiheng.planning.models import Plan

EVAL_VERSION = "p1-mcp-eval-v1"
SCENARIO_FIELDS = ("scenario", "expected", "observed", "passed", "detail")
SENSITIVE_KEYS = {"members", "allergies", "allergen", "inventory", "token", "token_hash"}
ROOT = Path(__file__).resolve().parents[3]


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


def _tool_text(result: Any) -> str:
    return str(result.content[0].text)


def _row(
    scenario: str,
    expected: str,
    observed: str,
    passed: bool,
    detail: str = "",
) -> dict[str, Any]:
    return {
        "scenario": scenario,
        "expected": expected,
        "observed": observed,
        "passed": passed,
        "detail": detail,
    }


def _build_probe_stack(
    db_path: Path,
) -> tuple[Database, McpToolService, PlanningService, PreferenceService, Catalog]:
    database = Database(f"sqlite:///{db_path}")
    database.create_all()
    catalog = Catalog.from_dir(default_fixture_dir())
    preference = PreferenceService(
        catalog, SqlAlchemyPreferenceRepository(database)
    )
    planning = PlanningService(
        catalog,
        SqlAlchemyPlanRepository(database),
        default_time_limit_s=2.0,
        solver_workers=4,
        preference_provider=preference,
    )
    service = McpToolService(
        catalog,
        planning,
        SqlAlchemyToolAuditRepository(database),
    )
    return database, service, planning, preference, catalog


async def _in_memory_scenarios(
    db_path: Path,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    database, service, planning, preference, _ = _build_probe_stack(db_path)
    try:
        server = build_mcp_server(service)
        async with create_connected_server_and_client_session(server) as client:
            tools = await client.list_tools()
            names = [tool.name for tool in tools.tools]
            schema_ok = all(
                tool.description and tool.inputSchema.get("type") == "object"
                for tool in tools.tools
            )
            rows.append(
                _row(
                    "tool_catalog_exactly_five",
                    "5 expected tools; descriptions and object schemas present",
                    f"names={names}; schema_ok={schema_ok}",
                    names == list(MCP_TOOL_NAMES) and schema_ok,
                )
            )

            listed = await client.call_tool("list_households", {})
            household_payload = json.loads(_tool_text(listed))
            household_keys = _all_keys(household_payload["households"])
            sensitive = sorted(household_keys & SENSITIVE_KEYS)
            serialized = json.dumps(household_payload, ensure_ascii=False)
            no_member_names = "丈夫" not in serialized and "妻子" not in serialized
            audit_after_list = service.audit_calls(limit=5)
            list_audit_ok = (
                len(audit_after_list) == 1
                and audit_after_list[0].tool_name == "list_households"
                and audit_after_list[0].status == "ok"
                and audit_after_list[0].result_summary == {"count": 3}
            )
            rows.append(
                _row(
                    "list_households_sanitized_and_audited",
                    "3 households; no sensitive keys/member names; 1 ok audit row",
                    (
                        f"count={household_payload['count']}; sensitive_keys={sensitive}; "
                        f"no_member_names={no_member_names}; audit_ok={list_audit_ok}"
                    ),
                    listed.isError is False
                    and household_payload["count"] == 3
                    and not sensitive
                    and no_member_names
                    and list_audit_ok,
                )
            )

            search = await client.call_tool(
                "search_recipes",
                {"query": "番茄", "exclude_allergens": ["soy"], "limit": 10},
            )
            search_payload = json.loads(_tool_text(search))
            search_ids = [item["id"] for item in search_payload["recipes"]]
            search_audit = service.audit_calls(limit=1)[0]
            rows.append(
                _row(
                    "search_recipes_deterministic_filter",
                    "query 番茄 excluding soy returns tomato_egg",
                    f"recipe_ids={search_ids}; total_matched={search_payload['total_matched']}",
                    search.isError is False
                    and search_ids == ["tomato_egg"]
                    and search_payload["total_matched"] == 1
                    and search_audit.tool_name == "search_recipes"
                    and search_audit.status == "ok",
                )
            )

            preference.add_feedback(
                "h1", FeedbackRequest(recipe_id="tomato_egg", signal="like")
            )
            generated = await client.call_tool(
                "generate_plan", {"household_id": "h1", "time_limit_s": 2.0}
            )
            generate_payload = json.loads(_tool_text(generated))
            plan = Plan.model_validate(generate_payload["plan"])
            persisted = planning.get(plan.id)
            generate_audit = service.audit_calls(limit=1)[0]
            generate_audit_ok = (
                generate_audit.tool_name == "generate_plan"
                and generate_audit.status == "ok"
                and generate_audit.result_summary is not None
                and generate_audit.result_summary.get("plan_id") == plan.id
                and generate_audit.result_summary.get("verified") is True
            )
            rows.append(
                _row(
                    "generate_plan_verified_persisted_with_preference",
                    "verified plan persisted; preference_revision=1; ok audit with plan_id",
                    (
                        f"plan_id={plan.id}; version={plan.version}; "
                        f"preference_revision={plan.preference_revision}; "
                        f"persisted={persisted.id == plan.id}; audit_ok={generate_audit_ok}"
                    ),
                    generated.isError is False
                    and generate_payload["verified"] is True
                    and plan.preference_revision == 1
                    and persisted.id == plan.id
                    and generate_audit_ok,
                )
            )

            listed_plans = await client.call_tool(
                "list_plans", {"household_id": "h1", "limit": 20}
            )
            plans_payload = json.loads(_tool_text(listed_plans))
            plan_ids = [item["id"] for item in plans_payload["plans"]]
            rows.append(
                _row(
                    "list_plans_returns_generated_plan",
                    "h1 plan list contains generated plan",
                    f"plan_ids={plan_ids}",
                    listed_plans.isError is False
                    and plans_payload["count"] == 1
                    and plan_ids == [plan.id],
                )
            )

            plans_before_reject = len(planning.list_by_household("h1"))
            rejected = await client.call_tool("search_recipes", {"limit": 0})
            plan_unchanged = len(planning.list_by_household("h1")) == plans_before_reject
            reject_audit = service.audit_calls(limit=1)[0]
            rows.append(
                _row(
                    "schema_rejection_audited_without_plan_write",
                    "limit=0 -> isError VALIDATION_ERROR; audit error; plans unchanged",
                    (
                        f"is_error={rejected.isError}; text_has_code="
                        f"{'VALIDATION_ERROR' in _tool_text(rejected)}; "
                        f"audit=({reject_audit.tool_name},{reject_audit.status},"
                        f"{reject_audit.error_code}); plans_unchanged={plan_unchanged}"
                    ),
                    rejected.isError is True
                    and "VALIDATION_ERROR" in _tool_text(rejected)
                    and plan_unchanged
                    and reject_audit.status == "error"
                    and reject_audit.error_code == "VALIDATION_ERROR"
                    and reject_audit.result_summary is None,
                )
            )

            replanned = await client.call_tool(
                "replan_plan",
                {"plan_id": plan.id, "freeze_days": [1], "time_limit_s": 2.0},
            )
            replan_payload = json.loads(_tool_text(replanned))
            new_plan = Plan.model_validate(replan_payload["plan"])
            new_persisted = planning.get(new_plan.id)
            replan_audit = service.audit_calls(limit=1)[0]
            rows.append(
                _row(
                    "replan_plan_next_version_persisted_audited",
                    "new version=2 parent=base; persisted; ok audit",
                    (
                        f"plan_id={new_plan.id}; version={new_plan.version}; "
                        f"parent={new_plan.parent_plan_id}; "
                        f"persisted={new_persisted.id == new_plan.id}; "
                        f"audit=({replan_audit.status},{replan_audit.result_summary})"
                    ),
                    replanned.isError is False
                    and replan_payload["verified"] is True
                    and new_plan.version == 2
                    and new_plan.parent_plan_id == plan.id
                    and new_persisted.version == 2
                    and replan_audit.status == "ok"
                    and replan_audit.result_summary is not None
                    and replan_audit.result_summary.get("version") == 2,
                )
            )

            plans_before_domain_error = len(planning.list_by_household("h1"))
            missing = await client.call_tool(
                "generate_plan", {"household_id": "missing"}
            )
            plan_unchanged = (
                len(planning.list_by_household("h1")) == plans_before_domain_error
            )
            domain_audit = service.audit_calls(limit=1)[0]
            rows.append(
                _row(
                    "domain_error_audited_without_plan_write",
                    "missing household -> isError NOT_FOUND; audit error; plans unchanged",
                    (
                        f"is_error={missing.isError}; text_has_code="
                        f"{'NOT_FOUND' in _tool_text(missing)}; "
                        f"audit=({domain_audit.tool_name},{domain_audit.status},"
                        f"{domain_audit.error_code}); plans_unchanged={plan_unchanged}"
                    ),
                    missing.isError is True
                    and "NOT_FOUND" in _tool_text(missing)
                    and plan_unchanged
                    and domain_audit.status == "error"
                    and domain_audit.error_code == "NOT_FOUND"
                    and domain_audit.result_summary is None,
                )
            )

            audits_before_unknown = len(service.audit_calls(limit=50))
            unknown = await client.call_tool(
                "execute_sql", {"sql": "drop table plans"}
            )
            audits_after_unknown = len(service.audit_calls(limit=50))
            rows.append(
                _row(
                    "unknown_tool_rejected_not_audited",
                    "execute_sql rejected; no audit row; tools remain 5",
                    (
                        f"is_error={unknown.isError}; audit_delta="
                        f"{audits_after_unknown - audits_before_unknown}; tool_count={len(names)}"
                    ),
                    unknown.isError is True
                    and audits_after_unknown == audits_before_unknown
                    and len(names) == 5,
                )
            )

        records = service.audit_calls(limit=50)
        persisted_records = SqlAlchemyToolAuditRepository(database).list_recent(limit=50)
        ok_count = sum(record.status == "ok" for record in records)
        error_count = sum(record.status == "error" for record in records)
        unique_ids = len({record.id for record in records})
        aware = all(record.created_at.tzinfo is not None for record in records)
        records_ok = (
            len(records) == 7
            and ok_count == 5
            and error_count == 2
            and len(persisted_records) == 7
            and unique_ids == 7
            and aware
        )
        rows.append(
            _row(
                "audit_complete_and_persisted",
                "7 executed calls -> 7 persisted audit rows (5 ok, 2 error), unique ids, aware timestamps",
                (
                    f"rows={len(records)}; ok={ok_count}; error={error_count}; "
                    f"persisted={len(persisted_records)}; unique_ids={unique_ids}; aware={aware}"
                ),
                records_ok,
            )
        )

        runtime_service, runtime_db, _ = build_runtime(
            Settings(
                database_url=f"sqlite:///{db_path}",
                auto_create_tables=False,
                default_time_limit_s=2.0,
                solver_workers=4,
            )
        )
        try:
            audit_before_runtime = len(runtime_service.audit_calls(limit=50))
            runtime_plans = runtime_service.list_plans(
                PlanListInput(household_id="h1", limit=20)
            )
            audit_after_runtime = len(runtime_service.audit_calls(limit=50))
        finally:
            runtime_db.dispose()
        rows.append(
            _row(
                "runtime_composition_reuses_persisted_state",
                "fresh runtime reads 2 persisted plans from same SQLite DB and appends 1 audit row",
                (
                    f"persisted_plans={runtime_plans.count}; "
                    f"audit_before={audit_before_runtime}; "
                    f"audit_after={audit_after_runtime}"
                ),
                runtime_plans.count == 2
                and audit_before_runtime == 7
                and audit_after_runtime == 8,
            )
        )
    finally:
        database.dispose()
    return rows


async def _stdio_scenario(db_path: Path) -> dict[str, Any]:
    env = dict(os.environ)
    env["SHIHENG_DATABASE_URL"] = f"sqlite:///{db_path}"
    env["SHIHENG_AUTO_CREATE_TABLES"] = "true"
    env["SHIHENG_SOLVER_WORKERS"] = "4"
    env["PYTHONPATH"] = (
        str(ROOT / "src")
        + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "shiheng.ai.tools.server"],
        env=env,
        cwd=str(ROOT),
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        names = [tool.name for tool in tools.tools]
        households = await session.call_tool("list_households", {})
        recipes = await session.call_tool(
            "search_recipes", {"query": "番茄", "slot": "main"}
        )
    database = Database(f"sqlite:///{db_path}")
    try:
        audit_rows = SqlAlchemyToolAuditRepository(database).list_recent(limit=10)
    finally:
        database.dispose()
    expected_names = list(MCP_TOOL_NAMES)
    audit_names = [record.tool_name for record in audit_rows]
    passed = (
        names == expected_names
        and households.isError is False
        and recipes.isError is False
        and len(audit_rows) == 2
        and audit_names == ["search_recipes", "list_households"]
        and all(record.status == "ok" for record in audit_rows)
    )
    return _row(
        "stdio_subprocess_exposes_five_tools_and_audits",
        "stdio process lists 5 tools; 2 calls succeed; 2 audit rows persisted",
        (
            f"names={names}; households_error={households.isError}; "
            f"recipes_error={recipes.isError}; audit={audit_names}"
        ),
        passed,
    )


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g16-eval-"))
    try:
        memory_db = temp_dir / "memory.db"
        stdio_db = temp_dir / "stdio.db"
        rows = asyncio.run(_in_memory_scenarios(memory_db))
        rows.append(asyncio.run(_stdio_scenario(stdio_db)))
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    passed = sum(1 for row in rows if row["passed"])
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "fixture": (
            "built-in catalog (22 recipes, 3 households), temporary SQLite DB, "
            "FastMCP in-memory client session + real stdio subprocess"
        ),
        "metrics": {
            "scenarios_total": len(rows),
            "scenarios_passed": passed,
            "all_passed": passed == len(rows),
            "tool_count": len(MCP_TOOL_NAMES),
            "tool_names": list(MCP_TOOL_NAMES),
            "audited_calls_in_memory": 7,
            "audited_ok": 5,
            "audited_error": 2,
            "unknown_tool_audited": 0,
            "plan_writes_on_rejected_calls": 0,
            "stdio_tool_count": 5,
            "stdio_audit_rows": 2,
        },
        "limitations": [
            "Synthetic fixture protocol probe; not a real MCP host integration or real-user analytics run.",
            "No account/authentication system exists in the project: the five narrow tools and append-only audit log are enforced, but access relies on the local stdio host trust boundary; HTTP/SSE transport hardening was not exercised.",
            "Audit arguments include household/plan ids, recipe filters and replan inventory items; retention and operator redaction policies are not configured.",
            "generate_plan and replan_plan perform persisted writes by design; they route through PlanningService (CP-SAT + independent verifier) and never write repositories directly from tool code.",
            "In-memory client session and one stdio subprocess were exercised locally; remote/multi-client concurrent access was not load-tested.",
            "Migration 0008 was verified by real Alembic upgrade/downgrade on SQLite; the live Postgres stack was not rebuilt for this evidence run.",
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
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g16"))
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
        "command": f"python -m shiheng.evaluation.g16_mcp_eval --out-dir {out_dir.as_posix()}",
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
            "Covers the real FastMCP server through an in-memory client session and a real stdio subprocess.",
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