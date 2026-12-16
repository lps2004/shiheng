"""Deterministic MCP tool service with append-only audit for every call."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal, TypeVar

from shiheng.ai.tools.contracts import (
    GeneratePlanInput,
    GeneratePlanResult,
    HouseholdBrief,
    HouseholdListResult,
    McpToolName,
    PlanListInput,
    PlanListResult,
    PlanSummaryView,
    RecipeBrief,
    RecipeSearchInput,
    RecipeSearchResult,
    ReplanPlanInput,
    ReplanPlanResult,
    ToolCallRecord,
)
from shiheng.application.planning_service import PlanningService
from shiheng.application.ports import ToolAuditRepository
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan
from shiheng.shared.errors import DomainError

Clock = Callable[[], datetime]
ResultT = TypeVar("ResultT")


class McpToolService:
    """Narrow tool surface over PlanningService and Catalog.

    Tools never touch repositories directly for business writes: plan
    generation/replanning go through PlanningService (solver + independent
    verifier). Every executed invocation appends one audit row.
    """

    def __init__(
        self,
        catalog: Catalog,
        planning: PlanningService,
        audits: ToolAuditRepository,
        *,
        clock: Clock | None = None,
    ) -> None:
        self._catalog = catalog
        self._planning = planning
        self._audits = audits
        self._clock = clock or (lambda: datetime.now(UTC))

    def list_households(self) -> HouseholdListResult:
        def action() -> HouseholdListResult:
            briefs = [
                HouseholdBrief(
                    id=household.id,
                    name=household.name,
                    member_count=len(household.members),
                    weekly_budget_cny=float(household.weekly_budget_cny),
                    currency=household.currency,
                    equipment=sorted(household.equipment),
                    max_cook_minutes=household.max_cook_minutes,
                    inventory_lot_count=len(household.inventory),
                )
                for household in sorted(
                    self._catalog.households.values(), key=lambda item: item.id
                )
            ]
            return HouseholdListResult(households=briefs, count=len(briefs))

        return self._run(
            "list_households",
            {},
            action,
            lambda result: {"count": result.count},
        )

    def search_recipes(self, params: RecipeSearchInput) -> RecipeSearchResult:
        def action() -> RecipeSearchResult:
            query = (params.query or "").strip().lower()
            tokens = [token for token in query.split() if token]
            excluded_ids = set(params.exclude_recipe_ids)
            excluded_allergens = {
                allergen.strip().lower() for allergen in params.exclude_allergens
            }
            matched: list[RecipeBrief] = []
            for recipe in sorted(self._catalog.recipes.values(), key=lambda r: r.id):
                if recipe.id in excluded_ids:
                    continue
                if params.slot is not None and recipe.slot != params.slot:
                    continue
                if params.cuisine is not None and recipe.cuisine != params.cuisine:
                    continue
                if (
                    params.max_time_minutes is not None
                    and recipe.time_minutes > params.max_time_minutes
                ):
                    continue
                if tokens:
                    haystack = f"{recipe.name} {recipe.id} {recipe.cuisine}".lower()
                    if not all(token in haystack for token in tokens):
                        continue
                allergens = recipe.allergens(self._catalog.foods)
                if allergens & excluded_allergens:
                    continue
                matched.append(
                    RecipeBrief(
                        id=recipe.id,
                        name=recipe.name,
                        cuisine=recipe.cuisine,
                        slot=recipe.slot,
                        time_minutes=recipe.time_minutes,
                        servings=recipe.servings,
                        equipment=sorted(recipe.equipment),
                        allergens=sorted(allergens),
                    )
                )
            total = len(matched)
            recipes = matched[: params.limit]
            return RecipeSearchResult(
                recipes=recipes,
                count=len(recipes),
                total_matched=total,
                truncated=total > len(recipes),
            )

        return self._run(
            "search_recipes",
            params.model_dump(mode="json"),
            action,
            lambda result: {
                "count": result.count,
                "total_matched": result.total_matched,
                "truncated": result.truncated,
            },
        )

    def list_plans(self, params: PlanListInput) -> PlanListResult:
        def action() -> PlanListResult:
            plans = self._planning.list_by_household(params.household_id)
            views = [self._plan_summary(plan) for plan in plans[: params.limit]]
            return PlanListResult(plans=views, count=len(views))

        return self._run(
            "list_plans",
            params.model_dump(mode="json"),
            action,
            lambda result: {"count": result.count},
        )

    def generate_plan(self, params: GeneratePlanInput) -> GeneratePlanResult:
        def action() -> GeneratePlanResult:
            plan = self._planning.generate(
                params.household_id, time_limit_s=params.time_limit_s
            )
            return GeneratePlanResult(plan=plan)

        return self._run(
            "generate_plan",
            params.model_dump(mode="json"),
            action,
            lambda result: self._plan_result_summary(result.plan),
        )

    def replan_plan(self, params: ReplanPlanInput) -> ReplanPlanResult:
        def action() -> ReplanPlanResult:
            plan = self._planning.replan(
                params.plan_id,
                budget_cny=params.budget_cny,
                add_allergies={
                    member_id: frozenset(allergens)
                    for member_id, allergens in params.add_allergies.items()
                },
                inventory=params.inventory,
                freeze_days=tuple(params.freeze_days),
                time_limit_s=params.time_limit_s,
            )
            return ReplanPlanResult(plan=plan)

        return self._run(
            "replan_plan",
            params.model_dump(mode="json"),
            action,
            lambda result: self._plan_result_summary(result.plan),
        )

    def audit_calls(self, limit: int = 50) -> list[ToolCallRecord]:
        return self._audits.list_recent(limit=limit)

    def record_rejected(
        self,
        tool_name: McpToolName,
        arguments: dict[str, object],
        error_code: str = "VALIDATION_ERROR",
    ) -> None:
        """Audit a call rejected by the MCP argument schema before execution."""
        self._record(
            tool_name,
            arguments,
            status="error",
            error_code=error_code,
            latency_ms=0,
            result_summary=None,
            suppress_audit_errors=True,
        )

    def _run(
        self,
        tool_name: McpToolName,
        arguments: dict[str, object],
        action: Callable[[], ResultT],
        summarize: Callable[[ResultT], dict[str, object]],
    ) -> ResultT:
        started = time.perf_counter()
        try:
            result = action()
        except DomainError as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            self._record(
                tool_name,
                arguments,
                status="error",
                error_code=exc.code,
                latency_ms=elapsed_ms,
                result_summary=None,
                suppress_audit_errors=True,
            )
            raise
        except Exception:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            self._record(
                tool_name,
                arguments,
                status="error",
                error_code="INTERNAL_ERROR",
                latency_ms=elapsed_ms,
                result_summary=None,
                suppress_audit_errors=True,
            )
            raise
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        self._record(
            tool_name,
            arguments,
            status="ok",
            error_code=None,
            latency_ms=elapsed_ms,
            result_summary=summarize(result),
            suppress_audit_errors=False,
        )
        return result

    def _record(
        self,
        tool_name: McpToolName,
        arguments: dict[str, object],
        *,
        status: Literal["ok", "error"],
        error_code: str | None,
        latency_ms: int,
        result_summary: dict[str, object] | None,
        suppress_audit_errors: bool,
    ) -> None:
        record = ToolCallRecord(
            id=f"mcp_{uuid.uuid4().hex[:16]}",
            tool_name=tool_name,
            arguments=dict(arguments),
            status=status,
            error_code=error_code,
            latency_ms=max(latency_ms, 0),
            result_summary=result_summary,
            created_at=self._clock(),
        )
        try:
            self._audits.add(record)
        except Exception:
            if not suppress_audit_errors:
                raise

    @staticmethod
    def _plan_summary(plan: Plan) -> PlanSummaryView:
        return PlanSummaryView(
            id=plan.id,
            household_id=plan.household_id,
            version=plan.version,
            parent_plan_id=plan.parent_plan_id,
            status=plan.status,
            total_cost_cny=plan.total_cost_cents / 100,
            solve_ms=plan.solve_ms,
            preference_revision=plan.preference_revision,
            created_at=plan.created_at,
        )

    @staticmethod
    def _plan_result_summary(plan: Plan) -> dict[str, object]:
        return {
            "plan_id": plan.id,
            "version": plan.version,
            "status": plan.status,
            "total_cost_cents": plan.total_cost_cents,
            "preference_revision": plan.preference_revision,
            "verified": True,
        }