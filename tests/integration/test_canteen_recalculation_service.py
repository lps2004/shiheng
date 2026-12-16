from __future__ import annotations

import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

import pytest

from shiheng.application.canteen_report_service import (
    CanteenReportService,
    CanteenTaskManager,
    TaskCancelled,
)
from shiheng.canteen.adjustments import CanteenRecalculationRequest
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.models import (
    CanteenTaskView,
    CycleMenuDraft,
    CycleMenuEntry,
    DishSwap,
)
from shiheng.canteen.verifier import verify_cycle_menu
from shiheng.infrastructure.canteen_report_repository import (
    SqlAlchemyCanteenReportRepository,
)
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import CanteenReportRow
from shiheng.shared.errors import NotFoundError, ValidationError


def _payload(db_path: Path, report_id: str) -> str:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            f"SELECT payload FROM {CanteenReportRow.__tablename__} WHERE id = ?",
            (report_id,),
        ).fetchone()
    assert row is not None
    return str(row[0])


def _row_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            f"SELECT COUNT(*) FROM {CanteenReportRow.__tablename__}"
        ).fetchone()
    assert row is not None
    return int(row[0])


def _draft_from_report(report, catalog) -> CycleMenuDraft:
    entries: list[CycleMenuEntry] = []
    for day in report.menu:
        for meal in day.meals:
            for dish in meal.dishes:
                entries.append(
                    CycleMenuEntry(
                        day=day.day,
                        meal=meal.meal,
                        slot=dish.slot,
                        dish_id=dish.dish_id,
                        servings=dish.servings,
                    )
                )
    return CycleMenuDraft(
        id="cmenu-test",
        canteen_id=catalog.canteen.id,
        start_date=report.created_at.date(),
        days=report.summary.days if report.summary else catalog.canteen.days,
        entries=tuple(entries),
        status="feasible",
        solve_ms=report.solve_ms,
        objective_millicents=report.objective_millicents,
    )


def test_recalculation_creates_versioned_chain_and_keeps_parents_immutable() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g19-chain-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        repository = SqlAlchemyCanteenReportRepository(database)
        catalog = load_canteen_catalog()
        service = CanteenReportService(
            catalog,
            repository,
            default_time_limit_s=10.0,
            solver_workers=4,
        )
        base = service.generate(catalog.canteen.id)
        assert base.status == "ok"
        assert base.version == 1
        assert base.parent_report_id is None
        assert base.adjustments == []
        assert base.parameters is not None
        base_payload_before = _payload(db_path, base.id)

        version_two = service.recalculate(
            base.id,
            CanteenRecalculationRequest.model_validate(
                {"budget": {"total_budget_cny": "360000.00"}}
            ),
        )
        assert version_two.status == "ok"
        assert version_two.consistent is True
        assert version_two.version == 2
        assert version_two.parent_report_id == base.id
        assert version_two.summary is not None
        assert version_two.summary.total_budget_cents == 36_000_000
        assert version_two.adjustments[0].kind == "budget"
        assert version_two.adjustments[0].summary == "总预算 ¥380000.00 → ¥360000.00"
        assert version_two.parameters is not None
        assert str(version_two.parameters.total_budget_cny) == "360000.00"

        version_three = service.recalculate(
            version_two.id,
            CanteenRecalculationRequest.model_validate(
                {"capacities": [{"meal_type": "lunch", "labor_count": 5}]}
            ),
        )
        assert version_three.status == "ok"
        assert version_three.consistent is True
        assert version_three.version == 3
        assert version_three.parent_report_id == version_two.id
        assert version_three.summary is not None
        # Effective budget from v2 is carried into v3; v3 records only its delta.
        assert version_three.summary.total_budget_cents == 36_000_000
        assert version_three.parameters is not None
        assert str(version_three.parameters.total_budget_cny) == "360000.00"
        lunch_capacity = next(
            item
            for item in version_three.parameters.capacities
            if item.meal_type == "lunch"
        )
        assert lunch_capacity.labor_count == 5
        assert [item.kind for item in version_three.adjustments] == ["capacity"]
        assert version_three.adjustments[0].summary == "产能：午餐 用工人数 10 → 5"
        lunch_rows = [row for row in version_three.capacity if row.meal == "lunch"]
        assert lunch_rows
        assert all(row.labor_capacity_minutes == 600 for row in lunch_rows)

        # Parents remain byte-identical in the database and when read back.
        assert _payload(db_path, base.id) == base_payload_before
        v2_payload_before = _payload(db_path, version_two.id)
        assert v2_payload_before
        assert service.get(base.id).version == 1
        assert service.get(base.id).adjustments == []
        assert service.get(base.id).parameters is not None
        assert str(service.get(base.id).parameters.total_budget_cny) == "380000.00"
        assert service.get(version_two.id).version == 2
        assert service.get(version_two.id).adjustments[0].kind == "budget"
        assert service.get(version_three.id).version == 3
        assert _row_count(db_path) == 3
        assert _payload(db_path, version_two.id) == v2_payload_before

        # Re-open the same SQLite file with fresh adapters.
        fresh_database = Database(f"sqlite:///{db_path}")
        try:
            fresh_repository = SqlAlchemyCanteenReportRepository(fresh_database)
            loaded = fresh_repository.get(version_three.id)
            assert loaded is not None
            assert loaded.version == 3
            assert loaded.parent_report_id == version_two.id
            summaries = {
                item.id: item for item in fresh_repository.list_by_canteen(catalog.canteen.id)
            }
            assert summaries[base.id].version == 1
            assert summaries[base.id].parent_report_id is None
            assert summaries[version_two.id].version == 2
            assert summaries[version_two.id].parent_report_id == base.id
            assert summaries[version_three.id].version == 3
            assert summaries[version_three.id].parent_report_id == version_two.id
        finally:
            fresh_database.dispose()
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_dish_swap_recalculation_and_independent_verifier_checks_swap() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g19-swap-", dir=Path("tests")))
    database = Database(f"sqlite:///{temp_dir / 'canteen.db'}")
    try:
        database.create_all()
        repository = SqlAlchemyCanteenReportRepository(database)
        catalog = load_canteen_catalog()
        service = CanteenReportService(
            catalog,
            repository,
            default_time_limit_s=10.0,
            solver_workers=4,
        )
        base = service.generate(catalog.canteen.id)
        assert base.status == "ok"
        day_one = next(day for day in base.menu if day.day == 1)
        lunch = next(meal for meal in day_one.meals if meal.meal == "lunch")
        from_dish = next(dish for dish in lunch.dishes if dish.slot == "main")
        scheduled = {dish.dish_id for dish in lunch.dishes}
        week_usage: dict[str, int] = {}
        for day in base.menu:
            if day.day > 7:
                continue
            for meal in day.meals:
                for dish in meal.dishes:
                    week_usage[dish.dish_id] = week_usage.get(dish.dish_id, 0) + 1
        facts = catalog.facts()
        equipment = set(catalog.capacity("lunch").equipment)
        to_dish_id = min(
            (
                dish_id
                for dish_id in facts
                if dish_id != from_dish.dish_id
                and dish_id not in scheduled
                and week_usage.get(dish_id, 0) < catalog.canteen.max_dish_per_week
                and facts[dish_id].slot == "main"
                and "lunch" in facts[dish_id].dish.meal_types
                and set(facts[dish_id].equipment) <= equipment
            ),
            key=lambda dish_id: (facts[dish_id].cost_cents_per_serving, dish_id),
        )
        swap = DishSwap(
            day=1,
            meal="lunch",
            from_dish_id=from_dish.dish_id,
            to_dish_id=to_dish_id,
        )

        derived = service.recalculate(
            base.id,
            CanteenRecalculationRequest.model_validate(
                {
                    "dish_swaps": [
                        {
                            "day": 1,
                            "meal": "lunch",
                            "from_dish_id": swap.from_dish_id,
                            "to_dish_id": swap.to_dish_id,
                        }
                    ]
                }
            ),
        )

        assert derived.status == "ok"
        assert derived.consistent is True
        assert derived.version == 2
        assert derived.parent_report_id == base.id
        assert derived.summary is not None
        assert derived.summary.nutrition_passed == derived.summary.nutrition_checks
        assert [item.kind for item in derived.adjustments] == ["dish_swap"]
        assert derived.adjustments[0].before["from_dish_id"] == swap.from_dish_id
        assert derived.adjustments[0].after["to_dish_id"] == swap.to_dish_id
        new_lunch = next(
            meal
            for day in derived.menu
            if day.day == 1
            for meal in day.meals
            if meal.meal == "lunch"
        )
        new_ids = {dish.dish_id for dish in new_lunch.dishes}
        assert swap.to_dish_id in new_ids
        assert swap.from_dish_id not in new_ids
        assert derived.parameters == base.parameters

        # Negative proof: the independent verifier rejects a menu that did not
        # receive the requested swap, and accepts the recalibrated swapped menu.
        base_draft = _draft_from_report(base, catalog)
        assert verify_cycle_menu(catalog, base_draft).passed is True
        wrong = verify_cycle_menu(catalog, base_draft, dish_swaps=(swap,))
        assert wrong.passed is False
        assert any(
            violation.code == "DISH_SWAP_NOT_APPLIED" for violation in wrong.violations
        )
        derived_draft = _draft_from_report(derived, catalog)
        right = verify_cycle_menu(catalog, derived_draft, dish_swaps=(swap,))
        assert right.passed is True
        assert right.violations == ()
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_infeasible_recalc_and_rejections_leave_no_unexpected_state() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g19-reject-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        repository = SqlAlchemyCanteenReportRepository(database)
        catalog = load_canteen_catalog()
        service = CanteenReportService(
            catalog,
            repository,
            default_time_limit_s=10.0,
            solver_workers=4,
        )
        base = service.generate(catalog.canteen.id)
        assert base.status == "ok"
        base_payload_before = _payload(db_path, base.id)
        rows_before = _row_count(db_path)

        with pytest.raises(NotFoundError, match="unknown canteen report"):
            service.prepare_recalculation(
                "creport-missing",
                CanteenRecalculationRequest.model_validate(
                    {"budget": {"total_budget_cny": "360000.00"}}
                ),
            )
        invalid_swap = CanteenRecalculationRequest.model_validate(
            {
                "dish_swaps": [
                    {
                        "day": 1,
                        "meal": "lunch",
                        "from_dish_id": "c_ld_not_in_menu",
                        "to_dish_id": "c_ld_chicken_broccoli",
                    }
                ]
            }
        )
        with pytest.raises(ValidationError, match="not scheduled"):
            service.prepare_recalculation(base.id, invalid_swap)
        with pytest.raises(TaskCancelled):
            service.recalculate(
                base.id,
                CanteenRecalculationRequest.model_validate(
                    {"budget": {"total_budget_cny": "360000.00"}}
                ),
                should_cancel=lambda: True,
            )
        assert _row_count(db_path) == rows_before
        assert _payload(db_path, base.id) == base_payload_before

        infeasible = service.recalculate(
            base.id,
            CanteenRecalculationRequest.model_validate(
                {"budget": {"total_budget_cny": "1.00"}}
            ),
        )
        assert infeasible.status == "infeasible"
        assert infeasible.version == 2
        assert infeasible.parent_report_id == base.id
        assert infeasible.summary is None
        assert infeasible.menu == []
        assert infeasible.nutrition_checks == []
        assert infeasible.capacity == []
        assert infeasible.packaging == []
        assert infeasible.conflict_diagnosis is not None
        assert "cost" in infeasible.conflict_diagnosis.conflict_groups
        assert infeasible.adjustments[0].kind == "budget"
        assert infeasible.parameters is not None
        assert str(infeasible.parameters.total_budget_cny) == "1.00"
        assert _payload(db_path, base.id) == base_payload_before
        assert _row_count(db_path) == rows_before + 1

        with pytest.raises(ValidationError, match="only consistent ok"):
            service.prepare_recalculation(
                infeasible.id,
                CanteenRecalculationRequest.model_validate(
                    {"budget": {"total_budget_cny": "380000.00"}}
                ),
            )
        assert _row_count(db_path) == rows_before + 1
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def _wait_task(manager: CanteenTaskManager, task_id: str) -> CanteenTaskView:
    deadline = time.time() + 30
    while time.time() < deadline:
        view = manager.get(task_id)
        if view.status in {"succeeded", "failed", "cancelled"}:
            return view
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} did not finish")


def test_task_manager_cancels_queued_recalculation_and_retries_same_request() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g19-task-", dir=Path("tests")))
    database = Database(f"sqlite:///{temp_dir / 'canteen.db'}")
    manager: CanteenTaskManager | None = None
    try:
        database.create_all()
        repository = SqlAlchemyCanteenReportRepository(database)
        catalog = load_canteen_catalog()
        service = CanteenReportService(
            catalog,
            repository,
            default_time_limit_s=10.0,
            solver_workers=4,
        )
        base = service.generate(catalog.canteen.id)
        db_path = temp_dir / "canteen.db"
        base_payload_before = _payload(db_path, base.id)

        manager = CanteenTaskManager(service, max_workers=1)
        blocker = manager.start(catalog.canteen.id)
        queued = manager.start_recalculation(
            base.id,
            CanteenRecalculationRequest.model_validate(
                {"budget": {"total_budget_cny": "360000.00"}}
            ),
        )
        assert queued.kind == "recalculate"
        assert queued.source_report_id == base.id
        assert queued.canteen_id == catalog.canteen.id
        cancelled = manager.cancel(queued.id)
        assert cancelled.status == "cancelled"
        blocker_done = _wait_task(manager, blocker.id)
        assert blocker_done.status == "succeeded"
        assert blocker_done.kind == "generate"
        assert manager.get(queued.id).report_id is None
        assert _row_count(db_path) == 2  # base + blocker report

        retried = manager.retry(queued.id)
        assert retried.id != queued.id
        assert retried.kind == "recalculate"
        assert retried.source_report_id == base.id
        done = _wait_task(manager, retried.id)
        assert done.status == "succeeded", done
        assert done.report_id
        derived = service.get(done.report_id)
        assert derived.version == 2
        assert derived.parent_report_id == base.id
        assert derived.summary is not None
        assert derived.summary.total_budget_cents == 36_000_000
        assert _payload(db_path, base.id) == base_payload_before
        assert _row_count(db_path) == 3
    finally:
        if manager is not None:
            manager.shutdown()
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)