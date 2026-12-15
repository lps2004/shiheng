"""Plan generation and replanning use cases.

The verifier is the gate keeper: nothing is persisted or returned before it
independently recomputes allergens, budget, inventory, portions and grocery
packages.
"""

from __future__ import annotations

from decimal import Decimal

from shiheng.application.ports import PlanRepository
from shiheng.catalog.models import InventoryLot
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan
from shiheng.planning.replanning import replan_week
from shiheng.planning.solver import plan_week
from shiheng.shared.errors import NotFoundError, ValidationError, VerificationFailedError
from shiheng.verifier.verifier import verify_plan


class PlanningService:
    """Application service for the household planning slice."""

    def __init__(
        self,
        catalog: Catalog,
        repository: PlanRepository,
        *,
        default_time_limit_s: float = 5.0,
        solver_workers: int = 8,
    ) -> None:
        if default_time_limit_s <= 0:
            raise ValueError("default_time_limit_s must be positive")
        if solver_workers <= 0:
            raise ValueError("solver_workers must be positive")
        self._catalog = catalog
        self._repository = repository
        self._default_time_limit_s = default_time_limit_s
        self._solver_workers = solver_workers

    def generate(self, household_id: str, *, time_limit_s: float | None = None) -> Plan:
        limit = self._resolve_time_limit(time_limit_s)
        plan = plan_week(
            self._catalog,
            household_id,
            time_limit_s=limit,
            workers=self._solver_workers,
        )
        return self._verify_and_store(plan)

    def replan(
        self,
        base_plan_id: str,
        *,
        budget_cny: Decimal | float | None = None,
        add_allergies: dict[str, frozenset[str]] | None = None,
        inventory: list[InventoryLot] | None = None,
        freeze_days: tuple[int, ...] = (),
        exclude_recipe_ids: frozenset[str] = frozenset(),
        time_limit_s: float | None = None,
    ) -> Plan:
        base = self._repository.get(base_plan_id)
        if base is None:
            raise NotFoundError(f"unknown plan: {base_plan_id}")
        household = self._catalog.household(base.household_id)
        unknown_members = set(add_allergies or {}) - {member.id for member in household.members}
        if unknown_members:
            raise ValidationError(
                "unknown member ids in add_allergies: " + ", ".join(sorted(unknown_members))
            )
        if any(day < 1 or day > 7 for day in freeze_days):
            raise ValidationError("freeze_days must be between 1 and 7")
        limit = self._resolve_time_limit(time_limit_s)
        plan = replan_week(
            self._catalog,
            base,
            budget_cny=budget_cny,
            add_allergies=add_allergies,
            inventory=inventory,
            freeze_days=freeze_days,
            exclude_recipe_ids=exclude_recipe_ids,
            time_limit_s=limit,
            workers=self._solver_workers,
        )
        return self._verify_and_store(plan)

    def get(self, plan_id: str) -> Plan:
        plan = self._repository.get(plan_id)
        if plan is None:
            raise NotFoundError(f"unknown plan: {plan_id}")
        return plan

    def list_by_household(self, household_id: str) -> list[Plan]:
        self._catalog.household(household_id)
        return self._repository.list_by_household(household_id)

    def _resolve_time_limit(self, requested: float | None) -> float:
        limit = self._default_time_limit_s if requested is None else requested
        if limit < 0.5 or limit > 8.0:
            raise ValidationError("time_limit_s must be between 0.5 and 8.0")
        return limit

    def _verify_and_store(self, plan: Plan) -> Plan:
        report = verify_plan(self._catalog, plan)
        if not report.passed:
            raise VerificationFailedError(report.violations)
        self._repository.add(plan)
        return plan