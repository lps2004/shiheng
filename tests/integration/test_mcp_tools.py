from __future__ import annotations

import json
import shutil
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import FeedbackRequest
from shiheng.ai.tools.contracts import (
    GeneratePlanInput,
    PlanListInput,
    RecipeSearchInput,
    ReplanPlanInput,
)
from shiheng.ai.tools.service import McpToolService
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository
from shiheng.infrastructure.tool_audit_repository import SqlAlchemyToolAuditRepository
from shiheng.shared.errors import NotFoundError, ValidationError

T0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


@pytest.fixture()
def database() -> Database:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-mcp-", dir=Path("tests")))
    db = Database(f"sqlite:///{temp_dir / 'mcp.db'}")
    db.create_all()
    try:
        yield db
    finally:
        db.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


class _Clock:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> datetime:
        self.calls += 1
        return T0.replace(second=self.calls)


def _stack(
    database: Database, catalog: Catalog
) -> tuple[McpToolService, PlanningService, PreferenceService]:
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
    clock = _Clock()
    service = McpToolService(
        catalog,
        planning,
        SqlAlchemyToolAuditRepository(database),
        clock=clock,
    )
    return service, planning, preference


def test_list_households_is_sanitized_and_audited(
    database: Database, catalog: Catalog
) -> None:
    service, _, _ = _stack(database, catalog)

    result = service.list_households()

    assert result.count == 3
    assert [item.id for item in result.households] == ["h1", "h2", "h3"]
    h1 = result.households[0]
    assert h1.name == "两口之家"
    assert h1.member_count == 2
    assert h1.equipment == ["oven", "pot", "rice_cooker", "wok"]

    payload = result.model_dump(mode="json")
    keys = {
        key
        for household in payload["households"]
        for key in household
    }
    assert not (keys & {"members", "allergies", "allergens", "inventory"})

    records = SqlAlchemyToolAuditRepository(database).list_recent(limit=10)
    assert len(records) == 1
    assert records[0].tool_name == "list_households"
    assert records[0].status == "ok"
    assert records[0].error_code is None
    assert records[0].arguments == {}
    assert records[0].result_summary == {"count": 3}
    assert records[0].created_at.tzinfo is not None


def test_search_recipes_filters_are_deterministic_and_audited(
    database: Database, catalog: Catalog
) -> None:
    service, _, _ = _stack(database, catalog)

    by_query = service.search_recipes(RecipeSearchInput(query="番茄", limit=10))
    assert [item.id for item in by_query.recipes] == [
        "beef_tomato",
        "tomato_egg",
        "tomato_tofu",
    ]
    assert by_query.total_matched == 3
    assert by_query.truncated is False

    no_soy = service.search_recipes(
        RecipeSearchInput(query="番茄", exclude_allergens=["soy"])
    )
    assert [item.id for item in no_soy.recipes] == ["tomato_egg"]

    side_only = service.search_recipes(
        RecipeSearchInput(query="番茄", slot="side")
    )
    assert [item.id for item in side_only.recipes] == ["tomato_tofu"]

    quick_staples = service.search_recipes(
        RecipeSearchInput(slot="staple", max_time_minutes=10, limit=1)
    )
    assert [item.id for item in quick_staples.recipes] == ["oat_milk_bowl"]
    assert quick_staples.total_matched == 2
    assert quick_staples.truncated is True

    excluded = service.search_recipes(
        RecipeSearchInput(
            query="番茄", exclude_recipe_ids=["beef_tomato", "tomato_tofu"]
        )
    )
    assert [item.id for item in excluded.recipes] == ["tomato_egg"]

    records = service.audit_calls(limit=10)
    assert len(records) == 5
    assert [record.tool_name for record in records] == ["search_recipes"] * 5
    assert all(record.status == "ok" for record in records)
    assert records[0].arguments["query"] == "番茄"
    assert records[0].arguments["exclude_recipe_ids"] == [
        "beef_tomato",
        "tomato_tofu",
    ]


def test_generate_and_list_plans_use_planning_service_and_preference(
    database: Database, catalog: Catalog
) -> None:
    service, planning, preference = _stack(database, catalog)
    preference.add_feedback(
        "h1", FeedbackRequest(recipe_id="tomato_egg", signal="like")
    )

    generated = service.generate_plan(
        GeneratePlanInput(household_id="h1", time_limit_s=2.0)
    )
    assert generated.verified is True
    assert generated.plan.household_id == "h1"
    assert generated.plan.preference_revision == 1
    assert planning.get(generated.plan.id).id == generated.plan.id

    listed = service.list_plans(PlanListInput(household_id="h1", limit=20))
    assert listed.count == 1
    assert listed.plans[0].id == generated.plan.id
    assert listed.plans[0].version == 1
    assert listed.plans[0].preference_revision == 1

    records = service.audit_calls(limit=10)
    assert [record.tool_name for record in records] == [
        "list_plans",
        "generate_plan",
    ]
    assert records[1].status == "ok"
    assert records[1].result_summary is not None
    assert records[1].result_summary["plan_id"] == generated.plan.id
    assert records[1].result_summary["verified"] is True
    assert records[1].result_summary["preference_revision"] == 1


def test_replan_creates_next_version_and_persists_audit(
    database: Database, catalog: Catalog
) -> None:
    service, planning, _ = _stack(database, catalog)
    base = service.generate_plan(
        GeneratePlanInput(household_id="h1", time_limit_s=2.0)
    ).plan

    replanned = service.replan_plan(
        ReplanPlanInput(
            plan_id=base.id,
            budget_cny=Decimal("500"),
            freeze_days=[1],
            time_limit_s=2.0,
        )
    )

    assert replanned.verified is True
    new_plan = replanned.plan
    assert new_plan.id != base.id
    assert new_plan.version == 2
    assert new_plan.parent_plan_id == base.id
    assert planning.get(new_plan.id).version == 2
    assert len(planning.list_by_household("h1")) == 2

    records = SqlAlchemyToolAuditRepository(database).list_recent(limit=10)
    replan_record = next(r for r in records if r.tool_name == "replan_plan")
    assert replan_record.status == "ok"
    assert replan_record.arguments["plan_id"] == base.id
    assert replan_record.arguments["freeze_days"] == [1]
    assert replan_record.arguments["budget_cny"] == "500"
    assert replan_record.result_summary is not None
    assert replan_record.result_summary["version"] == 2
    assert replan_record.result_summary["plan_id"] == new_plan.id


def test_domain_errors_are_audited_and_do_not_write_plans(
    database: Database, catalog: Catalog
) -> None:
    service, planning, _ = _stack(database, catalog)
    base = service.generate_plan(
        GeneratePlanInput(household_id="h1", time_limit_s=2.0)
    ).plan
    before = len(planning.list_by_household("h1"))

    with pytest.raises(NotFoundError):
        service.generate_plan(GeneratePlanInput(household_id="missing"))
    with pytest.raises(NotFoundError):
        service.list_plans(PlanListInput(household_id="missing"))
    with pytest.raises(NotFoundError):
        service.replan_plan(ReplanPlanInput(plan_id="missing"))
    with pytest.raises(ValidationError):
        service.replan_plan(
            ReplanPlanInput(
                plan_id=base.id,
                add_allergies={"ghost_member": ["milk"]},
            )
        )

    assert len(planning.list_by_household("h1")) == before
    records = service.audit_calls(limit=20)
    errors = [record for record in records if record.status == "error"]
    assert len(errors) == 4
    assert {record.tool_name for record in errors} == {
        "generate_plan",
        "list_plans",
        "replan_plan",
    }
    assert [record.error_code for record in errors] == [
        "VALIDATION_ERROR",
        "NOT_FOUND",
        "NOT_FOUND",
        "NOT_FOUND",
    ]
    assert all(record.result_summary is None for record in errors)

    persisted = SqlAlchemyToolAuditRepository(database).list_recent(limit=20)
    assert len(persisted) == len(records)
    assert len({record.id for record in persisted}) == len(persisted)


def test_protocol_server_exposes_exactly_five_tools_and_audits_errors(
    database: Database, catalog: Catalog
) -> None:
    import asyncio

    from mcp.shared.memory import create_connected_server_and_client_session

    from shiheng.ai.tools.server import build_mcp_server

    service, _, _ = _stack(database, catalog)
    server = build_mcp_server(service)

    async def scenario() -> None:
        async with create_connected_server_and_client_session(server) as client:
            tools = await client.list_tools()
            assert [tool.name for tool in tools.tools] == [
                "list_households",
                "search_recipes",
                "list_plans",
                "generate_plan",
                "replan_plan",
            ]
            assert all(tool.description for tool in tools.tools)
            assert all(tool.inputSchema["type"] == "object" for tool in tools.tools)

            listed = await client.call_tool("list_households", {})
            assert listed.isError is False
            payload = json.loads(listed.content[0].text)
            assert payload["count"] == 3
            assert "members" not in payload["households"][0]

            generated = await client.call_tool(
                "generate_plan",
                {"household_id": "h1", "time_limit_s": 2.0},
            )
            assert generated.isError is False
            plan_id = json.loads(generated.content[0].text)["plan"]["id"]

            replanned = await client.call_tool(
                "replan_plan",
                {"plan_id": plan_id, "freeze_days": [1], "time_limit_s": 2.0},
            )
            assert replanned.isError is False
            assert json.loads(replanned.content[0].text)["plan"]["version"] == 2

            failed_domain = await client.call_tool(
                "generate_plan", {"household_id": "missing"}
            )
            assert failed_domain.isError is True
            assert "NOT_FOUND" in failed_domain.content[0].text

            failed_schema = await client.call_tool("search_recipes", {"limit": 0})
            assert failed_schema.isError is True
            assert "VALIDATION_ERROR" in failed_schema.content[0].text

            unknown = await client.call_tool("execute_sql", {"sql": "drop table plans"})
            assert unknown.isError is True

    asyncio.run(scenario())

    records = service.audit_calls(limit=50)
    assert {
        (record.tool_name, record.status, record.error_code)
        for record in records
    } == {
        ("list_households", "ok", None),
        ("generate_plan", "ok", None),
        ("replan_plan", "ok", None),
        ("generate_plan", "error", "NOT_FOUND"),
        ("search_recipes", "error", "VALIDATION_ERROR"),
    }
    assert len(records) == 5
    assert all(record.tool_name != "execute_sql" for record in records)