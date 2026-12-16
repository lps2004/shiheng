from __future__ import annotations

import hashlib
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from shiheng.application.share_contracts import ShareLink
from shiheng.application.share_service import PlanShareService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import PlanShareLinkRow
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.share_link_repository import SqlAlchemyShareLinkRepository
from shiheng.planning.solver import plan_week
from shiheng.shared.errors import NotFoundError, ValidationError

T0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
TOKEN_A = "token-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
TOKEN_B = "token-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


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


@pytest.fixture()
def database() -> Database:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-share-", dir=Path("tests")))
    db = Database(f"sqlite:///{temp_dir / 'share.db'}")
    db.create_all()
    try:
        yield db
    finally:
        db.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


class _Clock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


def _service(
    database: Database, catalog: Catalog, clock: _Clock, tokens: list[str]
) -> PlanShareService:
    token_iterator = iter(tokens)
    id_counter = iter(range(1, 100))
    return PlanShareService(
        catalog,
        SqlAlchemyPlanRepository(database),
        SqlAlchemyShareLinkRepository(database),
        token_factory=lambda: next(token_iterator),
        share_id_factory=lambda: f"shr_test_{next(id_counter)}",
        clock=clock,
    )


def _seeded_plan(database: Database, catalog: Catalog) -> str:
    plan = plan_week(catalog, "h1", time_limit_s=4.0, workers=1)
    SqlAlchemyPlanRepository(database).add(plan)
    return plan.id


def test_create_stores_only_hash_and_public_view_has_no_pii(
    database: Database, catalog: Catalog
) -> None:
    plan_id = _seeded_plan(database, catalog)
    clock = _Clock(T0)
    service = PlanShareService(
        catalog,
        SqlAlchemyPlanRepository(database),
        SqlAlchemyShareLinkRepository(database),
        token_factory=lambda: TOKEN_A,
        share_id_factory=lambda: "shr_public_test",
        clock=clock,
    )

    created = service.create(plan_id)
    assert created.token == TOKEN_A
    assert created.public_path == f"/api/v1/shared/plans/{TOKEN_A}"
    assert created.link.id == "shr_public_test"
    assert created.link.status == "active"
    assert created.link.expires_at == T0 + timedelta(days=7)
    assert TOKEN_A not in created.link.model_dump_json()
    assert "token_hash" not in created.link.model_dump_json()

    with database.session() as session:
        row = session.get(PlanShareLinkRow, "shr_public_test")
        assert row is not None
        assert row.token_hash == hashlib.sha256(TOKEN_A.encode()).hexdigest()
        assert row.token_hash != TOKEN_A
        assert TOKEN_A not in row.token_hash

    view = service.resolve_public(TOKEN_A)
    dumped = view.model_dump(mode="json")
    text = view.model_dump_json()
    assert dumped["schema_version"] == "p1-share-v1"
    assert dumped["plan_version"] == 1
    assert len(dumped["days"]) == 7
    assert dumped["days"][0]["items"]
    assert dumped["grocery"]

    # Field whitelist: no internal/identity/member/health/financial-planning fields.
    assert _all_keys(dumped) == {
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
    household = catalog.household("h1")
    forbidden_values = [
        plan_id,
        "shr_public_test",
        TOKEN_A,
        hashlib.sha256(TOKEN_A.encode()).hexdigest(),
        "h1",
        household.name,
        *[member.name for member in household.members],
    ]
    for forbidden in forbidden_values:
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
        assert forbidden_key not in _all_keys(dumped)

    # A fresh adapter/service reads the same persisted link and renders recipe names.
    fresh = PlanShareService(
        catalog,
        SqlAlchemyPlanRepository(database),
        SqlAlchemyShareLinkRepository(database),
        clock=clock,
    )
    reloaded = fresh.resolve_public(TOKEN_A)
    assert reloaded == view
    plan = SqlAlchemyPlanRepository(database).get(plan_id)
    assert plan is not None
    first_item = plan.days[0].items[0]
    assert reloaded.days[0].items[0].recipe_name == catalog.recipe(first_item.recipe_id).name


def test_revoke_expiry_and_uniform_not_found(
    database: Database, catalog: Catalog
) -> None:
    plan_id = _seeded_plan(database, catalog)
    clock = _Clock(T0)
    tokens = [TOKEN_A, TOKEN_B]
    service = _service(database, catalog, clock, tokens)
    created = service.create(plan_id, expires_in_days=1)
    share_id = created.link.id

    # Cross-household revoke is rejected and leaves the link active.
    with pytest.raises(NotFoundError):
        service.revoke("h2", share_id)
    assert service.resolve_public(TOKEN_A).plan_version == 1

    # Active until the expiry instant; exactly at expiry it is unavailable.
    clock.current = T0 + timedelta(days=1) - timedelta(seconds=1)
    assert service.resolve_public(TOKEN_A).plan_version == 1
    assert service.list_for_plan(plan_id)[0].status == "active"

    clock.current = T0 + timedelta(days=1)
    with pytest.raises(NotFoundError) as expired_error:
        service.resolve_public(TOKEN_A)
    assert service.list_for_plan(plan_id)[0].status == "expired"
    expired_message = expired_error.value.message

    # Revoke is idempotent and removes access immediately.
    revoked = service.revoke("h1", share_id)
    assert revoked.status == "revoked"
    assert revoked.revoked_at == clock.current
    clock.current = clock.current + timedelta(hours=1)
    again = service.revoke("h1", share_id)
    assert again.revoked_at == revoked.revoked_at
    with pytest.raises(NotFoundError) as revoked_error:
        service.resolve_public(TOKEN_A)
    assert revoked_error.value.message == expired_message

    # Unknown token is indistinguishable from revoked/expired.
    with pytest.raises(NotFoundError) as unknown_error:
        service.resolve_public("unknown-token-xxxxxxxxxxxxxxxxxxxxxxxx")
    assert unknown_error.value.message == expired_message

    with pytest.raises(NotFoundError):
        service.revoke("h1", "shr_missing")
    with pytest.raises(NotFoundError):
        service.create("plan_missing")


def test_service_validation_and_defensive_mismatch_checks(
    database: Database, catalog: Catalog
) -> None:
    plan_id = _seeded_plan(database, catalog)
    clock = _Clock(T0)
    service = PlanShareService(
        catalog,
        SqlAlchemyPlanRepository(database),
        SqlAlchemyShareLinkRepository(database),
        token_factory=lambda: TOKEN_A,
        share_id_factory=lambda: "shr_validation",
        clock=clock,
    )
    for bad in (0, -1, 91, True):
        with pytest.raises(ValidationError):
            service.create(plan_id, expires_in_days=bad)
    assert service.list_for_plan(plan_id) == []

    # A dangling link whose plan disappeared or belongs to another household is unavailable.
    SqlAlchemyShareLinkRepository(database).add(
        ShareLink(
            id="shr_dangling",
            plan_id="plan_missing",
            household_id="h1",
            token_hash=hashlib.sha256(TOKEN_B.encode()).hexdigest(),
            created_at=T0,
            expires_at=T0 + timedelta(days=1),
        )
    )
    with pytest.raises(NotFoundError):
        service.resolve_public(TOKEN_B)
    bad = ShareLink(
        id="shr_wrong_owner",
        plan_id=plan_id,
        household_id="h2",
        token_hash=hashlib.sha256(("other-" + TOKEN_B).encode()).hexdigest(),
        created_at=T0,
        expires_at=T0 + timedelta(days=1),
    )
    SqlAlchemyShareLinkRepository(database).add(bad)
    with pytest.raises(NotFoundError):
        service.resolve_public("other-" + TOKEN_B)