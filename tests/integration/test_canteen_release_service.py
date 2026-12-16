from __future__ import annotations

import shutil
import sqlite3
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from shiheng.application.canteen_report_service import (
    CanteenReportService,
    CanteenTaskManager,
)
from shiheng.canteen.adjustments import CanteenRecalculationRequest
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.models import CanteenTaskView
from shiheng.canteen.release import CanteenPublishRequest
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


def _publication_columns(db_path: Path, report_id: str) -> tuple[object, object]:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            "SELECT published_at, publication_note FROM canteen_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
    assert row is not None
    return row[0], row[1]


def _service(database: Database) -> tuple[CanteenReportService, SqlAlchemyCanteenReportRepository]:
    repository = SqlAlchemyCanteenReportRepository(database)
    service = CanteenReportService(
        load_canteen_catalog(),
        repository,
        default_time_limit_s=10.0,
        solver_workers=4,
    )
    return service, repository


def test_publish_locks_report_persists_and_blocks_recalculation() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g20-publish-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        service, repository = _service(database)
        catalog = load_canteen_catalog()
        base = service.generate(catalog.canteen.id)
        assert base.status == "ok" and base.consistent is True
        assert base.locked is False
        assert base.published_at is None
        assert base.publication_note is None
        base_payload_before = _payload(db_path, base.id)
        rows_before = _row_count(db_path)
        request = CanteenRecalculationRequest.model_validate(
            {"budget": {"total_budget_cny": "360000.00"}}
        )
        prepared = service.prepare_recalculation(base.id, request)

        published = service.publish(
            base.id,
            CanteenPublishRequest.model_validate({"note": " 复核通过 "}),
        )
        assert published.id == base.id
        assert published.locked is True
        assert published.published_at is not None
        assert published.published_at.tzinfo is not None
        assert published.published_at.utcoffset() == UTC.utcoffset(published.published_at)
        assert published.publication_note == "复核通过"
        assert published.status == base.status
        assert published.summary == base.summary
        assert published.menu == base.menu
        assert published.parameters == base.parameters
        assert _row_count(db_path) == rows_before
        assert _payload(db_path, base.id) == base_payload_before
        raw_published_at, raw_note = _publication_columns(db_path, base.id)
        assert raw_published_at is not None
        assert raw_note == "复核通过"

        # Fresh adapters read the same persisted lock state from a new connection.
        fresh_database = Database(f"sqlite:///{db_path}")
        try:
            fresh_repository = SqlAlchemyCanteenReportRepository(fresh_database)
            loaded = fresh_repository.get(base.id)
            assert loaded is not None
            assert loaded.locked is True
            assert loaded.published_at == published.published_at
            assert loaded.published_at is not None
            assert loaded.published_at.tzinfo is not None
            assert loaded.publication_note == "复核通过"
            summaries = fresh_repository.list_by_canteen(catalog.canteen.id)
            assert len(summaries) == 1
            assert summaries[0].locked is True
            assert summaries[0].published_at == published.published_at
            assert summaries[0].publication_note == "复核通过"
        finally:
            fresh_database.dispose()

        published_at_before = published.published_at
        with pytest.raises(ValidationError, match="already locked"):
            service.publish(base.id, CanteenPublishRequest.model_validate({"note": "二次"}))
        assert service.get(base.id).published_at == published_at_before
        assert service.get(base.id).publication_note == "复核通过"
        assert repository.publish(
            base.id,
            published_at=datetime(2030, 1, 1, tzinfo=UTC),
            note="覆盖",
        ) is False
        assert _publication_columns(db_path, base.id)[1] == "复核通过"

        with pytest.raises(ValidationError, match="locked and cannot be recalculated"):
            service.prepare_recalculation(base.id, request)
        # Race: report was prepared before publish, then recalculate runs after lock.
        with pytest.raises(ValidationError, match="locked and cannot be recalculated"):
            service.recalculate(base.id, request, prepared=prepared)
        assert _row_count(db_path) == rows_before
        assert _payload(db_path, base.id) == base_payload_before
        assert service.get(base.id).published_at == published_at_before
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_task_manager_rejects_locked_recalculation_before_task_and_on_retry() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g20-task-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    manager: CanteenTaskManager | None = None
    try:
        database.create_all()
        service, _ = _service(database)
        catalog = load_canteen_catalog()
        base = service.generate(catalog.canteen.id)
        base_payload_before = _payload(db_path, base.id)
        manager = CanteenTaskManager(service, max_workers=1)
        request = CanteenRecalculationRequest.model_validate(
            {"budget": {"total_budget_cny": "360000.00"}}
        )

        blocker = manager.start(catalog.canteen.id)
        queued = manager.start_recalculation(base.id, request)
        assert queued.kind == "recalculate"
        cancelled = manager.cancel(queued.id)
        assert cancelled.status == "cancelled"
        assert _wait_task(manager, blocker.id).status == "succeeded"
        rows_after_blocker = _row_count(db_path)

        service.publish(base.id, CanteenPublishRequest(note="锁定"))
        with pytest.raises(ValidationError, match="locked and cannot be recalculated"):
            manager.start_recalculation(base.id, request)
        assert _row_count(db_path) == rows_after_blocker

        with pytest.raises(ValidationError, match="locked and cannot be recalculated"):
            manager.retry(queued.id)
        assert _row_count(db_path) == rows_after_blocker
        assert _payload(db_path, base.id) == base_payload_before
    finally:
        if manager is not None:
            manager.shutdown()
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_clone_creates_unlocked_branch_and_can_recalculate() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g20-clone-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        service, repository = _service(database)
        catalog = load_canteen_catalog()
        base = service.generate(catalog.canteen.id)
        published_base = service.publish(base.id, CanteenPublishRequest(note="基线"))
        base_payload_before = _payload(db_path, base.id)
        rows_before = _row_count(db_path)

        clone = service.clone_report(base.id)
        assert clone.id.startswith("creport-")
        assert clone.id != base.id
        assert clone.version == 2
        assert clone.parent_report_id == base.id
        assert clone.locked is False
        assert clone.published_at is None
        assert clone.publication_note is None
        assert clone.adjustments == []
        assert clone.status == base.status
        assert clone.consistent is True
        assert clone.data_version == base.data_version
        assert clone.solver_status == base.solver_status
        assert clone.objective_millicents == base.objective_millicents
        assert clone.summary == base.summary
        assert clone.menu == base.menu
        assert clone.nutrition_checks == base.nutrition_checks
        assert clone.capacity == base.capacity
        assert clone.packaging == base.packaging
        assert clone.parameters == base.parameters
        assert clone.created_at.tzinfo is not None
        assert _row_count(db_path) == rows_before + 1
        assert _payload(db_path, base.id) == base_payload_before
        assert service.get(base.id) == published_base
        fresh = SqlAlchemyCanteenReportRepository(Database(f"sqlite:///{db_path}"))
        try:
            loaded_clone = fresh.get(clone.id)
            assert loaded_clone is not None
            assert loaded_clone.locked is False
            assert loaded_clone.parent_report_id == base.id
            assert loaded_clone.publication_note is None
        finally:
            fresh._database.dispose()

        version_three = service.recalculate(
            clone.id,
            CanteenRecalculationRequest.model_validate(
                {"budget": {"total_budget_cny": "360000.00"}}
            ),
        )
        assert version_three.status == "ok"
        assert version_three.consistent is True
        assert version_three.version == 3
        assert version_three.parent_report_id == clone.id
        assert version_three.locked is False
        assert version_three.published_at is None
        assert version_three.summary is not None
        assert version_three.summary.total_budget_cents == 36_000_000
        assert _payload(db_path, base.id) == base_payload_before
        assert service.get(base.id).summary is not None
        assert service.get(base.id).summary.total_budget_cents == 38_000_000
        assert service.get(base.id).locked is True
        assert _row_count(db_path) == rows_before + 2

        sibling = service.clone_report(base.id)
        assert sibling.id != clone.id
        assert sibling.version == 2
        assert sibling.parent_report_id == base.id
        assert sibling.locked is False
        assert sibling.adjustments == []
        assert sibling.parameters == base.parameters
        assert _payload(db_path, base.id) == base_payload_before

        # Cloning an unlocked clone is also allowed and creates another branch.
        clone_of_clone = service.clone_report(clone.id)
        assert clone_of_clone.version == 3
        assert clone_of_clone.parent_report_id == clone.id
        assert clone_of_clone.id not in {base.id, clone.id, sibling.id, version_three.id}

        sibling_payload_before = _payload(db_path, sibling.id)
        first_time = datetime(2026, 12, 16, 16, 0, tzinfo=UTC)
        second_time = datetime(2026, 12, 17, 16, 0, tzinfo=UTC)
        assert repository.publish(sibling.id, published_at=first_time, note="第一") is True
        assert repository.publish(sibling.id, published_at=second_time, note="第二") is False
        locked_sibling = service.get(sibling.id)
        assert locked_sibling.locked is True
        assert locked_sibling.published_at == first_time
        assert locked_sibling.publication_note == "第一"
        assert _payload(db_path, sibling.id) == sibling_payload_before
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_release_rejections_for_unknown_infeasible_and_inconsistent_reports() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g20-reject-", dir=Path("tests")))
    db_path = temp_dir / "canteen.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.create_all()
        service, repository = _service(database)
        catalog = load_canteen_catalog()
        base = service.generate(catalog.canteen.id)
        infeasible = service.recalculate(
            base.id,
            CanteenRecalculationRequest.model_validate(
                {"budget": {"total_budget_cny": "1.00"}}
            ),
        )
        assert infeasible.status == "infeasible"
        inconsistent = base.model_copy(
            update={"id": "creport-inconsistent", "consistent": False}
        )
        unknown = base.model_copy(
            update={
                "id": "creport-unknown-status",
                "status": "unknown",
                "summary": None,
                "menu": [],
            }
        )
        repository.add(inconsistent)
        repository.add(unknown)
        base_payload_before = _payload(db_path, base.id)
        infeasible_payload_before = _payload(db_path, infeasible.id)
        inconsistent_payload_before = _payload(db_path, inconsistent.id)
        rows_before = _row_count(db_path)

        with pytest.raises(NotFoundError, match="unknown canteen report"):
            service.publish("creport-missing")
        with pytest.raises(NotFoundError, match="unknown canteen report"):
            service.clone_report("creport-missing")

        with pytest.raises(ValidationError, match="can be published"):
            service.publish(infeasible.id)
        with pytest.raises(ValidationError, match="can be cloned"):
            service.clone_report(infeasible.id)
        with pytest.raises(ValidationError, match="can be published"):
            service.publish(inconsistent.id)
        with pytest.raises(ValidationError, match="can be cloned"):
            service.clone_report(inconsistent.id)
        with pytest.raises(ValidationError, match="can be cloned"):
            service.clone_report(unknown.id)

        assert _row_count(db_path) == rows_before
        assert _payload(db_path, base.id) == base_payload_before
        assert _payload(db_path, infeasible.id) == infeasible_payload_before
        assert _payload(db_path, inconsistent.id) == inconsistent_payload_before
        assert service.get(base.id).locked is False
        assert service.get(infeasible.id).locked is False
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