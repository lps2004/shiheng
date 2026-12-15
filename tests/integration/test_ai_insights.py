from __future__ import annotations

import json
import shutil
import tempfile
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from shiheng.ai.fake import FakeLLMClient
from shiheng.ai.service import PlanInsightService
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository


@pytest.fixture()
def stack(catalog: Catalog) -> Iterator[tuple[PlanInsightService, PlanningService, FakeLLMClient]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-ai-", dir=Path("tests")))
    database = Database(f"sqlite:///{temp_dir / 'ai.db'}")
    database.create_all()
    plan_repository = SqlAlchemyPlanRepository(database)
    planning = PlanningService(catalog, plan_repository, default_time_limit_s=3.0, solver_workers=8)
    fake = FakeLLMClient([])
    insights = PlanInsightService(
        catalog,
        plan_repository,
        SqlAlchemyAIRunRepository(database),
        fake,
        planning,
    )
    try:
        yield insights, planning, fake
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def _base_plan(planning: PlanningService) -> str:
    plan = planning.generate("h1", time_limit_s=3.0)
    return plan.id


def _critique_json() -> str:
    return json.dumps(
        {
            "summary": "整体可执行，但主菜重复偏多。",
            "issues": [
                {
                    "code": "DIVERSITY",
                    "severity": "low",
                    "day": 1,
                    "message": "主菜重复出现。",
                    "suggestion": "下一版减少重复。",
                }
            ],
            "confidence": 0.8,
        },
        ensure_ascii=False,
    )


def test_critique_records_llm_run(
    stack: tuple[PlanInsightService, PlanningService, FakeLLMClient],
) -> None:
    insights, planning, fake = stack
    fake.set_texts([_critique_json()])
    plan_id = _base_plan(planning)

    result = insights.critique(plan_id)
    assert result.meta.source == "llm"
    assert result.critique.issues[0].code == "DIVERSITY"
    runs = insights.list_runs(plan_id)
    assert len(runs) == 1
    assert runs[0].kind == "critique"
    assert runs[0].prompt_version


def test_explanation_falls_back_on_ungrounded_number(
    stack: tuple[PlanInsightService, PlanningService, FakeLLMClient],
) -> None:
    insights, planning, fake = stack
    fake.set_texts(['{"text":"这份计划蛋白质 60g，非常健康。"}'])
    plan_id = _base_plan(planning)

    result = insights.explain(plan_id)
    assert result.meta.source == "fallback"
    assert result.meta.fallback_reason == "invalid_llm_output"
    assert "60g" not in result.text


def test_improve_applies_exclusion_and_creates_next_version(
    stack: tuple[PlanInsightService, PlanningService, FakeLLMClient],
) -> None:
    insights, planning, fake = stack
    plan_id = _base_plan(planning)
    base = planning.get(plan_id)
    used = [item.recipe_id for day in base.days for item in day.items]
    counts = Counter(used)
    # Excluding a recipe must be tested on a recipe whose affected days can be
    # re-solved while the unaffected days stay frozen. ``beef_tomato`` appears
    # once in the h1 fixture and has a feasible single-day replacement; picking
    # an arbitrary recipe (e.g. the only rice staple) tests infeasibility
    # handling instead of the happy path.
    excluded = (
        "beef_tomato"
        if "beef_tomato" in counts
        else next(recipe_id for recipe_id, count in counts.items() if count == 1)
    )
    fake.set_texts([
        _critique_json(),
        json.dumps(
            {"exclude_recipe_ids": [excluded], "reason": "减少重复"},
            ensure_ascii=False,
        ),
    ])

    result = insights.improve(plan_id, time_limit_s=5.0)
    assert result.applied is True, result.reason
    assert result.new_plan_id is not None
    new_plan = planning.get(result.new_plan_id)
    assert new_plan.version == 2
    assert new_plan.parent_plan_id == plan_id
    assert all(item.recipe_id != excluded for day in new_plan.days for item in day.items)
    assert result.changed_items > 0

    runs = insights.list_runs(plan_id)
    assert any(run.kind == "improvement" for run in runs)


def test_improve_reuses_recent_critique(
    stack: tuple[PlanInsightService, PlanningService, FakeLLMClient],
) -> None:
    insights, planning, fake = stack
    plan_id = _base_plan(planning)
    fake.set_texts([
        _critique_json(),
        json.dumps({"exclude_recipe_ids": [], "reason": "暂不排除"}, ensure_ascii=False),
    ])

    insights.critique(plan_id)
    result = insights.improve(plan_id)

    runs = insights.list_runs(plan_id)
    assert sum(run.kind == "critique" for run in runs) == 1
    improvement = next(run for run in runs if run.kind == "improvement")
    assert improvement.output["critique_reused"] is True
    assert result.applied is False
