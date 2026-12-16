from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from shiheng.ai.tools.contracts import (
    MCP_TOOL_NAMES,
    GeneratePlanInput,
    RecipeSearchInput,
    ReplanPlanInput,
    ToolCallRecord,
)
from shiheng.catalog.models import InventoryLot


def test_tool_names_and_search_input_bounds() -> None:
    assert MCP_TOOL_NAMES == (
        "list_households",
        "search_recipes",
        "list_plans",
        "generate_plan",
        "replan_plan",
    )
    params = RecipeSearchInput(query=" 番茄 ", slot="main", limit=50)
    assert params.limit == 50
    assert params.exclude_allergens == []

    for payload in (
        {"limit": 0},
        {"limit": 51},
        {"max_time_minutes": 0},
        {"max_time_minutes": 241},
        {"slot": "breakfast"},
        {"extra_field": 1},
    ):
        with pytest.raises(ValidationError):
            RecipeSearchInput.model_validate(payload)


def test_replan_input_validation_and_inventory_contract() -> None:
    params = ReplanPlanInput(
        plan_id="plan-1",
        budget_cny=Decimal("120.50"),
        inventory=[InventoryLot(food_id="tomato", grams=300)],
        freeze_days=[1, 7],
    )
    assert params.budget_cny == Decimal("120.50")
    assert params.freeze_days == [1, 7]

    for payload in (
        {"plan_id": "p", "freeze_days": [0]},
        {"plan_id": "p", "freeze_days": [8]},
        {"plan_id": "p", "budget_cny": 0},
        {"plan_id": "p", "time_limit_s": 0.4},
        {"plan_id": "p", "time_limit_s": 8.1},
        {"plan_id": ""},
        {"plan_id": "p", "unknown": True},
    ):
        with pytest.raises(ValidationError):
            ReplanPlanInput.model_validate(payload)


def test_generate_input_and_audit_record_contract() -> None:
    default = GeneratePlanInput(household_id="h1")
    assert default.time_limit_s is None
    with pytest.raises(ValidationError):
        GeneratePlanInput(household_id="h1", time_limit_s=0.4)

    record = ToolCallRecord(
        id="mcp_1",
        tool_name="list_households",
        arguments={},
        status="ok",
        latency_ms=0,
        result_summary={"count": 3},
        created_at=datetime(2026, 12, 16, tzinfo=UTC),
    )
    assert record.status == "ok"
    with pytest.raises(ValidationError):
        ToolCallRecord.model_validate(
            {
                **record.model_dump(mode="json"),
                "status": "unknown",
            }
        )