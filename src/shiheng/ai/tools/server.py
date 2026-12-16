"""FastMCP server exposing the five deterministic 食衡 planning tools.

Run over stdio:
    python -m shiheng.ai.tools.server

The server shares the same application services as the HTTP API (solver +
independent verifier + explicit preference memory) and writes one audit row
for every tool invocation. Tools are intentional and narrow: no arbitrary SQL,
no direct plan-repository writes, no bypass of planning verification.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import PreferenceWeights
from shiheng.ai.tools.contracts import (
    GeneratePlanInput,
    GeneratePlanResult,
    HouseholdListResult,
    McpToolName,
    PlanListInput,
    PlanListResult,
    RecipeCuisine,
    RecipeSearchInput,
    RecipeSearchResult,
    RecipeSlot,
    ReplanPlanInput,
    ReplanPlanResult,
)
from shiheng.ai.tools.service import McpToolService
from shiheng.api.config import Settings
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.models import InventoryLot
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.household_repository import SqlAlchemyHouseholdRepository
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository
from shiheng.infrastructure.tool_audit_repository import SqlAlchemyToolAuditRepository
from shiheng.shared.errors import DomainError


def _execute[InputT: BaseModel, ResultT](
    service: McpToolService,
    tool_name: McpToolName,
    raw_arguments: dict[str, Any],
    input_cls: type[InputT],
    action: Callable[[InputT], ResultT],
) -> ResultT:
    try:
        params = input_cls.model_validate(raw_arguments)
    except PydanticValidationError as exc:
        service.record_rejected(tool_name, raw_arguments, "VALIDATION_ERROR")
        first = exc.errors()[0]
        raise ToolError(f"VALIDATION_ERROR: {first.get('msg', 'invalid arguments')}") from exc
    try:
        return action(params)
    except DomainError as exc:
        raise ToolError(f"{exc.code}: {exc.message}") from exc


def build_mcp_server(service: McpToolService) -> FastMCP:
    """Register exactly the five audited tools on a FastMCP server."""
    mcp = FastMCP(
        name="shiheng-tools",
        instructions=(
            "食衡家庭周计划工具：仅暴露查询与规划用例。"
            "generate_plan / replan_plan 经 CP-SAT 求解并由独立校验器验证后落库，"
            "每次调用写入审计表 mcp_tool_calls。"
        ),
    )

    @mcp.tool(
        name="list_households",
        description=(
            "列出可用家庭及其脱敏摘要（预算、人数、设备、最长烹饪时间、库存批次数）；"
            "不返回成员姓名、过敏原等敏感信息。"
        ),
    )
    def list_households() -> HouseholdListResult:
        return service.list_households()

    @mcp.tool(
        name="search_recipes",
        description=(
            "按关键词/餐段/菜系/最长耗时/排除过敏原/排除菜谱 ID 搜索菜谱目录，"
            "返回确定性排序的菜谱摘要（最多 50 条）。"
        ),
    )
    def search_recipes(
        query: str | None = None,
        slot: RecipeSlot | None = None,
        cuisine: RecipeCuisine | None = None,
        max_time_minutes: int | None = None,
        exclude_allergens: list[str] | None = None,
        exclude_recipe_ids: list[str] | None = None,
        limit: int = 10,
    ) -> RecipeSearchResult:
        raw: dict[str, Any] = {
            "query": query,
            "slot": slot,
            "cuisine": cuisine,
            "max_time_minutes": max_time_minutes,
            "exclude_allergens": exclude_allergens or [],
            "exclude_recipe_ids": exclude_recipe_ids or [],
            "limit": limit,
        }
        return _execute(
            service, "search_recipes", raw, RecipeSearchInput, service.search_recipes
        )

    @mcp.tool(
        name="list_plans",
        description="列出指定家庭已生成的计划摘要（新→旧，最多 100 条）。"
    )
    def list_plans(household_id: str, limit: int = 20) -> PlanListResult:
        raw: dict[str, Any] = {"household_id": household_id, "limit": limit}
        return _execute(service, "list_plans", raw, PlanListInput, service.list_plans)

    @mcp.tool(
        name="generate_plan",
        description=(
            "为指定家庭生成并持久化一份周计划；经 CP-SAT 求解与独立校验器验证后才返回，"
            "自动应用该家庭显式偏好记忆。"
        ),
    )
    def generate_plan(
        household_id: str, time_limit_s: float | None = None
    ) -> GeneratePlanResult:
        raw: dict[str, Any] = {
            "household_id": household_id,
            "time_limit_s": time_limit_s,
        }
        return _execute(
            service, "generate_plan", raw, GeneratePlanInput, service.generate_plan
        )

    @mcp.tool(
        name="replan_plan",
        description=(
            "基于已有计划重规划（可调整预算、追加成员过敏原、替换库存、冻结天），"
            "生成新版本并校验后落库。"
        ),
    )
    def replan_plan(
        plan_id: str,
        budget_cny: float | None = None,
        add_allergies: dict[str, list[str]] | None = None,
        inventory: list[InventoryLot] | None = None,
        freeze_days: list[int] | None = None,
        time_limit_s: float | None = None,
    ) -> ReplanPlanResult:
        raw: dict[str, Any] = {
            "plan_id": plan_id,
            "budget_cny": budget_cny,
            "add_allergies": add_allergies or {},
            "inventory": (
                [item.model_dump(mode="json") for item in inventory]
                if inventory is not None
                else None
            ),
            "freeze_days": freeze_days or [],
            "time_limit_s": time_limit_s,
        }
        return _execute(
            service, "replan_plan", raw, ReplanPlanInput, service.replan_plan
        )

    return mcp


def build_runtime(settings: Settings | None = None) -> tuple[McpToolService, Database, FastMCP]:
    """Compose the MCP tool service from the same runtime settings as the API."""
    resolved = settings or Settings.from_env()
    database = Database(resolved.database_url)
    if resolved.auto_create_tables:
        database.create_all()
    catalog = Catalog.from_dir(resolved.catalog_dir)
    for household in SqlAlchemyHouseholdRepository(database).list_all():
        catalog.register_household(household)
    plan_repository = SqlAlchemyPlanRepository(database)
    preference_service = PreferenceService(
        catalog,
        SqlAlchemyPreferenceRepository(database),
        weights=PreferenceWeights(
            like=resolved.preference_like_weight,
            dislike=resolved.preference_dislike_weight,
            too_troublesome=resolved.preference_too_troublesome_weight,
        ),
        preference_unit_cents=resolved.preference_unit_cents,
    )
    planning = PlanningService(
        catalog,
        plan_repository,
        default_time_limit_s=resolved.default_time_limit_s,
        solver_workers=resolved.solver_workers,
        preference_provider=preference_service,
        preference_unit_cents=resolved.preference_unit_cents,
    )
    audits = SqlAlchemyToolAuditRepository(database)
    service = McpToolService(catalog, planning, audits)
    return service, database, build_mcp_server(service)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="食衡 MCP 工具服务（stdio）")
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default="stdio",
        help="MCP 传输方式，默认 stdio",
    )
    args = parser.parse_args(argv)
    _, database, mcp = build_runtime()
    try:
        mcp.run(transport=args.transport)
    finally:
        database.dispose()


if __name__ == "__main__":
    main()