"""Revocable read-only plan sharing service (P1, FR-H-16).

Security contract:
- Raw bearer token is generated with ``secrets.token_urlsafe(32)`` and returned
  only from ``create``; persistence stores only its SHA-256 digest.
- Public resolution returns a uniform ``NotFoundError`` for unknown, revoked,
  expired, or dangling share links (no oracle distinguishing them).
- The public projection is a field whitelist built from catalog-facing recipe
  names and grocery lines; it excludes household/member identifiers, names,
  allergies, budget, plan/share ids and internal solver fields.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from shiheng.application.ports import PlanRepository, ShareLinkRepository
from shiheng.application.share_contracts import (
    DEFAULT_SHARE_TTL_DAYS,
    MAX_SHARE_TTL_DAYS,
    SHARE_SCHEMA_VERSION,
    SharedGroceryItem,
    SharedPlanDay,
    SharedPlanItem,
    SharedPlanView,
    ShareLink,
    ShareLinkCreated,
    ShareLinkSummary,
    ShareStatus,
    hash_share_token,
)
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan
from shiheng.shared.errors import NotFoundError, ValidationError

_SHARE_UNAVAILABLE = "share link unavailable"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def _new_share_id() -> str:
    return f"shr_{secrets.token_hex(12)}"


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PlanShareService:
    def __init__(
        self,
        catalog: Catalog,
        plans: PlanRepository,
        repository: ShareLinkRepository,
        *,
        token_factory: Callable[[], str] | None = None,
        share_id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
        default_ttl_days: int = DEFAULT_SHARE_TTL_DAYS,
        max_ttl_days: int = MAX_SHARE_TTL_DAYS,
    ) -> None:
        if default_ttl_days < 1 or max_ttl_days < default_ttl_days:
            raise ValueError("invalid share ttl configuration")
        self._catalog = catalog
        self._plans = plans
        self._repository = repository
        self._token_factory = token_factory or _new_token
        self._share_id_factory = share_id_factory or _new_share_id
        self._clock = clock or _utc_now
        self._default_ttl_days = default_ttl_days
        self._max_ttl_days = max_ttl_days

    def create(
        self, plan_id: str, *, expires_in_days: int | None = None
    ) -> ShareLinkCreated:
        plan = self._require_plan(plan_id)
        ttl_days = self._default_ttl_days if expires_in_days is None else expires_in_days
        if not isinstance(ttl_days, int) or isinstance(ttl_days, bool):
            raise ValidationError("expires_in_days must be an integer")
        if ttl_days < 1 or ttl_days > self._max_ttl_days:
            raise ValidationError(
                f"expires_in_days must be between 1 and {self._max_ttl_days}"
            )
        token = self._token_factory()
        if not isinstance(token, str) or len(token) < 16:
            raise ValidationError("share token factory returned an invalid token")
        now = self._now()
        link = ShareLink(
            id=self._share_id_factory(),
            plan_id=plan.id,
            household_id=plan.household_id,
            token_hash=hash_share_token(token),
            created_at=now,
            expires_at=now + timedelta(days=ttl_days),
            revoked_at=None,
        )
        self._repository.add(link)
        return ShareLinkCreated(
            link=self._summary(link, now),
            token=token,
            public_path=f"/api/v1/shared/plans/{token}",
        )

    def list_for_plan(self, plan_id: str) -> list[ShareLinkSummary]:
        self._require_plan(plan_id)
        now = self._now()
        return [self._summary(link, now) for link in self._repository.list_by_plan(plan_id)]

    def revoke(self, household_id: str, share_id: str) -> ShareLinkSummary:
        now = self._now()
        link = self._repository.revoke(share_id, household_id, now)
        if link is None:
            raise NotFoundError(f"share link not found: {share_id}")
        return self._summary(link, now)

    def resolve_public(self, token: str) -> SharedPlanView:
        if not isinstance(token, str) or not token or len(token) > 256:
            raise NotFoundError(_SHARE_UNAVAILABLE)
        link = self._repository.get_by_token_hash(hash_share_token(token))
        if link is None or not self._is_active(link, self._now()):
            raise NotFoundError(_SHARE_UNAVAILABLE)
        plan = self._plans.get(link.plan_id)
        if plan is None or plan.household_id != link.household_id:
            raise NotFoundError(_SHARE_UNAVAILABLE)
        try:
            return self._public_view(plan, link.expires_at)
        except NotFoundError as exc:
            # A dangling recipe reference must not reveal a distinct error oracle.
            raise NotFoundError(_SHARE_UNAVAILABLE) from exc

    def _require_plan(self, plan_id: str) -> Plan:
        plan = self._plans.get(plan_id)
        if plan is None:
            raise NotFoundError(f"unknown plan: {plan_id}")
        return plan

    def _now(self) -> datetime:
        return _as_utc(self._clock())

    def _is_active(self, link: ShareLink, now: datetime) -> bool:
        return link.revoked_at is None and _as_utc(link.expires_at) > now

    def _summary(self, link: ShareLink, now: datetime) -> ShareLinkSummary:
        status: ShareStatus
        if link.revoked_at is not None:
            status = "revoked"
        elif _as_utc(link.expires_at) <= now:
            status = "expired"
        else:
            status = "active"
        return ShareLinkSummary(
            id=link.id,
            plan_id=link.plan_id,
            status=status,
            created_at=link.created_at,
            expires_at=link.expires_at,
            revoked_at=link.revoked_at,
        )

    def _public_view(self, plan: Plan, expires_at: datetime) -> SharedPlanView:
        days: list[SharedPlanDay] = []
        for day in plan.days:
            items: list[SharedPlanItem] = []
            for item in day.items:
                recipe = self._catalog.recipe(item.recipe_id)
                items.append(
                    SharedPlanItem(
                        meal=item.meal,
                        slot=item.slot,
                        recipe_name=recipe.name,
                        servings=item.servings,
                        cost_cny=item.cost_cents / 100.0,
                    )
                )
            days.append(SharedPlanDay(day=day.day, items=items))
        grocery = plan.grocery
        grocery_items: list[SharedGroceryItem] = []
        currency = "CNY"
        if grocery is not None:
            currency = grocery.currency
            grocery_items = [
                SharedGroceryItem(
                    name=row.name,
                    category=row.category,
                    purchase_g=row.purchase_g,
                    pack_count=row.pack_count,
                    pack_size_g=row.pack_size_g,
                    cost_cny=row.cost_cents / 100.0,
                )
                for row in grocery.items
            ]
        return SharedPlanView(
            schema_version=SHARE_SCHEMA_VERSION,
            plan_version=plan.version,
            currency=currency,
            total_cost_cny=plan.total_cost_cents / 100.0,
            days=days,
            grocery=grocery_items,
            expires_at=expires_at,
        )

    def __repr__(self) -> str:  # pragma: no cover - keeps token material out of repr
        return f"PlanShareService(default_ttl_days={self._default_ttl_days})"