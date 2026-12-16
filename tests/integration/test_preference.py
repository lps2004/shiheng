from __future__ import annotations

import shutil
import tempfile
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import FeedbackRequest, PreferenceWeights
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository
from shiheng.planning.models import Plan
from shiheng.shared.errors import NotFoundError
from shiheng.verifier.verifier import verify_plan


def _service(database: Database, catalog: Catalog) -> PreferenceService:
    return PreferenceService(
        catalog,
        SqlAlchemyPreferenceRepository(database),
        weights=PreferenceWeights(),
    )


@pytest.fixture()
def database() -> Database:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-pref-", dir=Path("tests")))
    db = Database(f"sqlite:///{temp_dir / 'pref.db'}")
    db.create_all()
    try:
        yield db
    finally:
        db.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def _recipe_counts(plan: Plan) -> Counter[str]:
    return Counter(item.recipe_id for day in plan.days for item in day.items)


def test_feedback_lifecycle_rebuilds_profile_and_restores_latest_event(
    database: Database, catalog: Catalog
) -> None:
    service = _service(database, catalog)
    t0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    first = service.add_feedback(
        "h1", FeedbackRequest(recipe_id="tomato_egg", signal="like"), now=t0
    )
    assert first.profile.revision == 1
    assert first.profile.recipe_weights == {"tomato_egg": 1.0}
    assert first.profile.total_events == 1
    assert first.event.household_id == "h1"

    second = service.add_feedback(
        "h1",
        FeedbackRequest(recipe_id="tomato_egg", signal="dislike"),
        now=t0 + timedelta(minutes=1),
    )
    assert second.profile.revision == 2
    assert second.profile.recipe_weights == {"tomato_egg": -1.0}
    assert second.profile.total_events == 2
    assert second.profile.signal_counts == {"like": 1, "dislike": 1, "too_troublesome": 0}

    # Persisted snapshot survives a fresh repository instance.
    reloaded = _service(database, catalog).get_profile("h1")
    assert reloaded.revision == 2
    assert reloaded.recipe_weights == {"tomato_egg": -1.0}
    assert reloaded.updated_at == t0 + timedelta(minutes=1)

    events = service.list_events("h1")
    assert [event.id for event in events] == [second.event.id, first.event.id]

    after_delete = service.delete_feedback(
        "h1", second.event.id, now=t0 + timedelta(minutes=2)
    )
    assert after_delete.revision == 3
    assert after_delete.recipe_weights == {"tomato_egg": 1.0}
    assert after_delete.total_events == 1
    assert [event.id for event in service.list_events("h1")] == [first.event.id]

    with pytest.raises(NotFoundError):
        service.delete_feedback("h1", second.event.id)

    cleared = service.clear_profile("h1")
    assert cleared.revision == 0
    assert cleared.recipe_weights == {}
    assert cleared.total_events == 0
    assert cleared.updated_at is None
    assert service.list_events("h1") == []
    assert service.get_profile("h1") == cleared


def test_feedback_rejects_unknown_household_and_recipe_without_side_effects(
    database: Database, catalog: Catalog
) -> None:
    service = _service(database, catalog)
    with pytest.raises(NotFoundError):
        service.add_feedback("h404", FeedbackRequest(recipe_id="tomato_egg", signal="like"))
    with pytest.raises(NotFoundError):
        service.add_feedback("h1", FeedbackRequest(recipe_id="nope", signal="like"))
    assert service.list_events("h1") == []
    assert service.get_profile("h1").revision == 0

    added = service.add_feedback("h1", FeedbackRequest(recipe_id="tomato_egg", signal="like"))
    # The event belongs to h1; a delete under another household must not remove it.
    with pytest.raises(NotFoundError):
        service.delete_feedback("h2", added.event.id)
    assert [event.id for event in service.list_events("h1")] == [added.event.id]
    assert service.get_profile("h2").total_events == 0


def test_plan_and_replan_apply_preferences_as_soft_ordering(
    database: Database, catalog: Catalog
) -> None:
    preference = PreferenceService(
        catalog,
        SqlAlchemyPreferenceRepository(database),
        preference_unit_cents=5000,
    )
    plans = SqlAlchemyPlanRepository(database)
    planner = PlanningService(
        catalog,
        plans,
        default_time_limit_s=4.0,
        solver_workers=1,
        preference_provider=preference,
        preference_unit_cents=5000,
    )

    baseline = planner.generate("h1")
    assert baseline.preference_revision is None
    assert verify_plan(catalog, baseline).passed
    top_recipe, top_count = _recipe_counts(baseline).most_common(1)[0]

    feedback = preference.add_feedback(
        "h1", FeedbackRequest(recipe_id=top_recipe, signal="dislike")
    )
    assert feedback.profile.revision == 1

    ranked = planner.generate("h1")
    assert ranked.preference_revision == 1
    assert ranked.id != baseline.id
    assert verify_plan(catalog, ranked).passed
    assert _recipe_counts(ranked)[top_recipe] < top_count

    replanned = planner.replan(ranked.id, freeze_days=(1,))
    assert replanned.preference_revision == 1
    assert replanned.version == 2
    assert replanned.parent_plan_id == ranked.id
    assert verify_plan(catalog, replanned).passed
    assert _recipe_counts(replanned)[top_recipe] < top_count
    assert replanned.days[0].model_dump() == ranked.days[0].model_dump()

    preference.clear_profile("h1")
    after_clear = planner.generate("h1")
    assert after_clear.preference_revision is None
    assert verify_plan(catalog, after_clear).passed