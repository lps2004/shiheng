"""Canteen report use case and the P0 in-process async task manager.

Scope P0: generate a read-only 28-day report (menu / nutrition / cost /
capacity / packaging / constraint report); no publish / lock / clone.

The report is only persisted when the independent verifier accepts the menu
and the report-level consistency checks agree with it. If the solver proves
infeasible, a conflict-diagnosis record is persisted instead of a menu.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol

from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.models import (
    CanteenReport,
    CanteenReportSummary,
    CanteenTaskView,
    CanteenViolation,
    ConflictDiagnosis,
)
from shiheng.canteen.report import build_canteen_report
from shiheng.canteen.solver import diagnose_infeasible, solve_cycle_menu
from shiheng.canteen.verifier import verify_cycle_menu
from shiheng.shared.errors import (
    CanteenVerificationFailedError,
    InfeasibleError,
    NotFoundError,
    ValidationError,
)


class TaskCancelled(Exception):
    """Internal signal that a queued/running task was cancelled."""


class CanteenReportRepository(Protocol):
    def add(self, report: CanteenReport) -> None: ...

    def get(self, report_id: str) -> CanteenReport | None: ...

    def list_by_canteen(self, canteen_id: str) -> list[CanteenReportSummary]: ...


class CanteenReportService:
    def __init__(
        self,
        catalog: CanteenCatalog,
        repository: CanteenReportRepository,
        *,
        default_time_limit_s: float = 60.0,
        solver_workers: int = 8,
        solve_seed: int = 20261216,
        minimize_cost: bool = False,
    ) -> None:
        self._catalog = catalog
        self._repository = repository
        self._default_time_limit_s = default_time_limit_s
        self._solver_workers = solver_workers
        self._solve_seed = solve_seed
        self._minimize_cost = minimize_cost

    @property
    def catalog(self) -> CanteenCatalog:
        return self._catalog

    def ensure_canteen(self, canteen_id: str) -> None:
        if canteen_id != self._catalog.canteen.id:
            raise NotFoundError(f"unknown canteen: {canteen_id}")

    def generate(
        self,
        canteen_id: str,
        *,
        time_limit_s: float | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> CanteenReport:
        self.ensure_canteen(canteen_id)
        limit = time_limit_s if time_limit_s is not None else self._default_time_limit_s
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()

        try:
            result = solve_cycle_menu(
                self._catalog,
                time_limit_s=limit,
                workers=self._solver_workers,
                seed=self._solve_seed,
                stop_after_first_solution=True,
                objective=self._minimize_cost,
            )
        except InfeasibleError as exc:
            return self._store_conflict_report(exc, limit, should_cancel)

        if should_cancel is not None and should_cancel():
            raise TaskCancelled()

        verification = verify_cycle_menu(self._catalog, result.draft)
        report = build_canteen_report(
            self._catalog, result.draft, verification=verification
        )
        if not verification.passed:
            raise CanteenVerificationFailedError(list(verification.violations))
        if not report.consistent or report.status != "ok":
            failed = [c.name for c in report.consistency_checks if not c.passed]
            raise CanteenVerificationFailedError(
                [
                    CanteenViolation(
                        code="REPORT_INCONSISTENT",
                        message="consistency checks failed: " + ", ".join(failed),
                    )
                ]
            )
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()
        self._repository.add(report)
        return report

    def _store_conflict_report(
        self,
        exc: InfeasibleError,
        limit: float,
        should_cancel: Callable[[], bool] | None,
    ) -> CanteenReport:
        code = exc.violations[0].code if exc.violations else None
        probe_limit = min(10.0, limit)
        status, groups, probes = diagnose_infeasible(
            self._catalog,
            time_limit_s=probe_limit,
            workers=self._solver_workers,
            seed=self._solve_seed,
            solver_violation_code=code,
        )
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()
        diagnosis = ConflictDiagnosis(
            solver_status=status,
            conflict_groups=tuple(groups),
            probes=probes,
            message=(
                "单约束放宽后可行, 相关约束组: " + ", ".join(groups)
                if status == "infeasible"
                else "未证明不可行或单约束放宽不足以恢复可行; 不返回菜单"
            ),
        )
        report = CanteenReport(
            id=f"creport-{uuid.uuid4().hex[:8]}",
            canteen_id=self._catalog.canteen.id,
            canteen_name=self._catalog.canteen.name,
            status="infeasible" if status == "infeasible" else "unknown",
            created_at=datetime.now(UTC),
            data_version=self._catalog.canteen.data_version,
            synthetic=self._catalog.canteen.synthetic,
            solver_status="infeasible" if status == "infeasible" else "unknown",
            solve_ms=0,
            objective_millicents=0,
            violations=[
                CanteenViolation(code=v.code, message=v.message) for v in exc.violations
            ],
            conflict_diagnosis=diagnosis,
        )
        self._repository.add(report)
        return report

    def get(self, report_id: str) -> CanteenReport:
        report = self._repository.get(report_id)
        if report is None:
            raise NotFoundError(f"unknown canteen report: {report_id}")
        return report

    def list_reports(self, canteen_id: str) -> list[CanteenReportSummary]:
        self.ensure_canteen(canteen_id)
        return self._repository.list_by_canteen(canteen_id)


@dataclass
class _TaskRecord:
    id: str
    canteen_id: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    report_id: str | None = None
    error: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def view(self) -> CanteenTaskView:
        return CanteenTaskView(
            id=self.id,
            canteen_id=self.canteen_id,
            status=self.status,
            created_at=self.created_at,
            started_at=self.started_at,
            finished_at=self.finished_at,
            report_id=self.report_id,
            error=self.error,
        )


class CanteenTaskManager:
    """In-process async task manager for P0 report generation.

    Deliberately single-process: the API runs one uvicorn worker in the compose
    setup. A multi-worker / Redis queue is out of P0 scope and would replace
    this class behind the same HTTP contract.
    """

    def __init__(self, service: CanteenReportService, *, max_workers: int = 1) -> None:
        self._service = service
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="canteen-report"
        )
        self._tasks: dict[str, _TaskRecord] = {}
        self._lock = threading.Lock()

    def start(self, canteen_id: str) -> CanteenTaskView:
        self._service.ensure_canteen(canteen_id)
        task = _TaskRecord(
            id=f"ctask-{uuid.uuid4().hex[:8]}",
            canteen_id=canteen_id,
            status="queued",
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._tasks[task.id] = task
        self._executor.submit(self._run, task.id)
        return task.view()

    def _run(self, task_id: str) -> None:
        with self._lock:
            task = self._tasks[task_id]
            if task.cancel_event.is_set():
                task.status = "cancelled"
                task.finished_at = datetime.now(UTC)
                return
            task.status = "running"
            task.started_at = datetime.now(UTC)
        try:
            report = self._service.generate(
                task.canteen_id, should_cancel=task.cancel_event.is_set
            )
        except TaskCancelled:
            with self._lock:
                task.status = "cancelled"
                task.finished_at = datetime.now(UTC)
            return
        except Exception as exc:  # task boundary records the error
            with self._lock:
                task.status = "failed"
                task.error = str(exc)
                task.finished_at = datetime.now(UTC)
            return
        with self._lock:
            if task.cancel_event.is_set():
                task.status = "cancelled"
                task.finished_at = datetime.now(UTC)
                return
            task.status = "succeeded"
            task.report_id = report.id
            task.finished_at = datetime.now(UTC)

    def get(self, task_id: str) -> CanteenTaskView:
        task = self._tasks.get(task_id)
        if task is None:
            raise NotFoundError(f"unknown canteen task: {task_id}")
        return task.view()

    def list_for_canteen(self, canteen_id: str) -> list[CanteenTaskView]:
        self._service.ensure_canteen(canteen_id)
        tasks = [t for t in self._tasks.values() if t.canteen_id == canteen_id]
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return [t.view() for t in tasks]

    def cancel(self, task_id: str) -> CanteenTaskView:
        task = self._tasks.get(task_id)
        if task is None:
            raise NotFoundError(f"unknown canteen task: {task_id}")
        with self._lock:
            if task.status in ("queued", "running"):
                task.cancel_event.set()
                task.status = "cancelled"
                task.finished_at = datetime.now(UTC)
            return task.view()

    def retry(self, task_id: str) -> CanteenTaskView:
        task = self._tasks.get(task_id)
        if task is None:
            raise NotFoundError(f"unknown canteen task: {task_id}")
        if task.status not in ("failed", "cancelled"):
            raise ValidationError("only failed or cancelled tasks can be retried")
        return self.start(task.canteen_id)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)