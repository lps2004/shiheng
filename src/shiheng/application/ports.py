"""Application use cases. Depends on domain ports, not on FastAPI or SQLAlchemy."""

from __future__ import annotations

from typing import Protocol

from shiheng.planning.models import Plan


class PlanRepository(Protocol):
    """Persistence port for generated plans."""

    def add(self, plan: Plan) -> None: ...

    def get(self, plan_id: str) -> Plan | None: ...

    def list_by_household(self, household_id: str) -> list[Plan]: ...