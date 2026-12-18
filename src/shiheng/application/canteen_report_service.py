"""Canteen report use case and the P0/P1 in-process async task manager.

Scope P0: generate a read-only 28-day report (menu / nutrition / cost /
capacity / packaging / constraint report).
Scope P1 FR-C-12: recalculate a derived report version from an existing
consistent ``ok`` report with explicit budget/standard/capacity/dish-swap
adjustments; the base report stays immutable.
Scope P1 FR-C-11: publish (lock) a consistent ``ok`` report; locked reports
reject recalculation, while cloning creates a new unlocked version without
touching the locked source.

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

from shiheng.canteen.adjustments import (
    CanteenRecalculationRequest,
    PreparedAdjustment,
    apply_recalculation,
    snapshot_from_catalog,
)
from shiheng.canteen.catalog import CanteenCatalog
from shiheng.canteen.comparison import (
    CanteenBaselineComparison,
    compare_report_with_baseline,
)
from shiheng.canteen.models import (
    AppliedAdjustment,
    CanteenParameterSnapshot,
    CanteenReport,
    CanteenReportSummary,
    CanteenTaskView,
    CanteenViolation,
    ConflictDiagnosis,
    CycleMenuDraft,
    DishSwap,
)
from shiheng.canteen.release import CanteenPublishRequest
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

    def publish(
        self,
        report_id: str,
        *,
        published_at: datetime,
        note: str | None,
    ) -> bool: ...


@dataclass(frozen=True)
class PreparedCanteenRecalculation:
    """Validated recalculation plan tied to one immutable parent report."""

    base_report: CanteenReport
    request: CanteenRecalculationRequest
    adjusted: PreparedAdjustment

    @property
    def next_version(self) -> int:
        return self.base_report.version + 1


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
        minimize_cost: bool | None = None,
    ) -> CanteenReport:
        self.ensure_canteen(canteen_id)
        limit = time_limit_s if time_limit_s is not None else self._default_time_limit_s
        objective = self._minimize_cost if minimize_cost is None else minimize_cost
        objective_mode: Literal["feasible", "cost"] = "cost" if objective else "feasible"
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()

        try:
            result = solve_cycle_menu(
                self._catalog,
                time_limit_s=limit,
                workers=self._solver_workers,
                seed=self._solve_seed,
                stop_after_first_solution=not objective,
                objective=objective,
            )
        except InfeasibleError as exc:
            return self._store_conflict_report(
                exc,
                limit,
                should_cancel,
                objective_mode=objective_mode,
            )

        if should_cancel is not None and should_cancel():
            raise TaskCancelled()

        report = self._build_ok_report(
            self._catalog,
            result.draft,
            objective_mode=objective_mode,
        )
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()
        self._repository.add(report)
        return report

    @staticmethod
    def _is_locked(report: CanteenReport) -> bool:
        return report.locked or report.published_at is not None

    @staticmethod
    def _ensure_releasable(report: CanteenReport, *, action: str) -> None:
        if report.status != "ok" or not report.consistent or report.summary is None:
            raise ValidationError(
                f"only consistent ok canteen reports can be {action}"
            )

    def _ensure_not_locked(self, report: CanteenReport) -> None:
        if self._is_locked(report):
            raise ValidationError(
                "canteen report is locked and cannot be recalculated; "
                f"clone it to a new version first: {report.id}"
            )

    def publish(
        self,
        report_id: str,
        request: CanteenPublishRequest | None = None,
    ) -> CanteenReport:
        """Publish and lock one consistent ``ok`` report without touching its payload."""
        report = self.get(report_id)
        if self._is_locked(report):
            raise ValidationError(f"canteen report is already locked: {report_id}")
        self._ensure_releasable(report, action="published")
        note = request.note if request is not None else None
        updated = self._repository.publish(
            report_id,
            published_at=datetime.now(UTC),
            note=note,
        )
        if not updated:
            current = self.get(report_id)
            if self._is_locked(current):
                raise ValidationError(f"canteen report is already locked: {report_id}")
            raise NotFoundError(f"unknown canteen report: {report_id}")
        return self.get(report_id)

    def clone_report(self, report_id: str) -> CanteenReport:
        """Create a new unlocked report version copied from an ok consistent report."""
        source = self.get(report_id)
        self._ensure_releasable(source, action="cloned")
        clone_payload = source.model_dump()
        clone_payload.update(
            {
                "id": f"creport-{uuid.uuid4().hex[:8]}",
                "created_at": datetime.now(UTC),
                "version": source.version + 1,
                "parent_report_id": source.id,
                "adjustments": [],
                "published_at": None,
                "locked": False,
                "publication_note": None,
            }
        )
        clone = CanteenReport.model_validate(clone_payload)
        self._repository.add(clone)
        return clone

    def prepare_recalculation(
        self,
        report_id: str,
        request: CanteenRecalculationRequest,
    ) -> PreparedCanteenRecalculation:
        """Validate a recalculation request synchronously without side effects."""
        base = self.get(report_id)
        self._ensure_not_locked(base)
        adjusted = apply_recalculation(
            self._catalog,
            base,
            request,
            next_version=base.version + 1,
        )
        return PreparedCanteenRecalculation(
            base_report=base,
            request=request,
            adjusted=adjusted,
        )

    def recalculate(
        self,
        report_id: str,
        request: CanteenRecalculationRequest,
        *,
        prepared: PreparedCanteenRecalculation | None = None,
        time_limit_s: float | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> CanteenReport:
        """Create a new derived report version; the parent report is immutable."""
        plan = prepared if prepared is not None else self.prepare_recalculation(report_id, request)
        if plan.base_report.id != report_id:
            raise ValidationError("prepared recalculation does not match report id")
        self._ensure_not_locked(self.get(report_id))
        base = plan.base_report
        adjusted = plan.adjusted
        limit = time_limit_s if time_limit_s is not None else self._default_time_limit_s
        objective = self._minimize_cost
        objective_mode: Literal["feasible", "cost"] = "cost" if objective else "feasible"
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()

        try:
            result = solve_cycle_menu(
                adjusted.catalog,
                time_limit_s=limit,
                workers=self._solver_workers,
                seed=self._solve_seed,
                stop_after_first_solution=not objective,
                objective=objective,
                dish_swaps=adjusted.dish_swaps,
            )
        except InfeasibleError as exc:
            return self._store_conflict_report(
                exc,
                limit,
                should_cancel,
                catalog=adjusted.catalog,
                version=plan.next_version,
                parent_report_id=base.id,
                adjustments=adjusted.adjustments,
                parameters=adjusted.parameters,
                dish_swaps=adjusted.dish_swaps,
                objective_mode=objective_mode,
            )

        if should_cancel is not None and should_cancel():
            raise TaskCancelled()

        report = self._build_ok_report(
            adjusted.catalog,
            result.draft,
            version=plan.next_version,
            objective_mode=objective_mode,
            parent_report_id=base.id,
            adjustments=adjusted.adjustments,
            parameters=adjusted.parameters,
            dish_swaps=adjusted.dish_swaps,
        )
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()
        self._repository.add(report)
        return report

    def _build_ok_report(
        self,
        catalog: CanteenCatalog,
        draft: CycleMenuDraft,
        *,
        version: int = 1,
        objective_mode: Literal["feasible", "cost"] = "feasible",
        parent_report_id: str | None = None,
        adjustments: tuple[AppliedAdjustment, ...] = (),
        parameters: CanteenParameterSnapshot | None = None,
        dish_swaps: tuple[DishSwap, ...] = (),
    ) -> CanteenReport:
        verification = verify_cycle_menu(catalog, draft, dish_swaps=dish_swaps)
        report = build_canteen_report(
            catalog,
            draft,
            verification=verification,
            version=version,
            objective_mode=objective_mode,
            parent_report_id=parent_report_id,
            adjustments=list(adjustments),
            parameters=parameters,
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
        return report

    def _store_conflict_report(
        self,
        exc: InfeasibleError,
        limit: float,
        should_cancel: Callable[[], bool] | None,
        *,
        catalog: CanteenCatalog | None = None,
        version: int = 1,
        objective_mode: Literal["feasible", "cost"] = "feasible",
        parent_report_id: str | None = None,
        adjustments: tuple[AppliedAdjustment, ...] = (),
        parameters: CanteenParameterSnapshot | None = None,
        dish_swaps: tuple[DishSwap, ...] = (),
    ) -> CanteenReport:
        target_catalog = catalog or self._catalog
        code = exc.violations[0].code if exc.violations else None
        probe_limit = min(10.0, limit)
        status, groups, probes = diagnose_infeasible(
            target_catalog,
            time_limit_s=probe_limit,
            workers=self._solver_workers,
            seed=self._solve_seed,
            solver_violation_code=code,
            dish_swaps=dish_swaps,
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
            canteen_id=target_catalog.canteen.id,
            canteen_name=target_catalog.canteen.name,
            status="infeasible" if status == "infeasible" else "unknown",
            created_at=datetime.now(UTC),
            version=version,
            objective_mode=objective_mode,
            parent_report_id=parent_report_id,
            adjustments=list(adjustments),
            parameters=(
                parameters
                if parameters is not None
                else snapshot_from_catalog(target_catalog)
            ),
            data_version=target_catalog.canteen.data_version,
            synthetic=target_catalog.canteen.synthetic,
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
        if report is None or report.canteen_id != self._catalog.canteen.id:
            raise NotFoundError(f"unknown canteen report: {report_id}")
        return report

    def list_reports(self, canteen_id: str) -> list[CanteenReportSummary]:
        self.ensure_canteen(canteen_id)
        return self._repository.list_by_canteen(canteen_id)

    def compare_with_baseline(self, report_id: str) -> CanteenBaselineComparison:
        """Read-only FR-C-14/FR-E-12 comparison; never mutates the report."""
        report = self.get(report_id)
        return compare_report_with_baseline(self._catalog, report)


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
    kind: Literal["generate", "recalculate"] = "generate"
    source_report_id: str | None = None
    recalc_request: CanteenRecalculationRequest | None = None
    minimize_cost: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def view(self) -> CanteenTaskView:
        return CanteenTaskView(
            id=self.id,
            canteen_id=self.canteen_id,
            status=self.status,
            created_at=self.created_at,
            kind=self.kind,
            source_report_id=self.source_report_id,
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

    def __init__(
        self,
        service: CanteenReportService | None = None,
        *,
        services: dict[str, CanteenReportService] | None = None,
        max_workers: int = 1,
    ) -> None:
        if service is not None and services is not None:
            raise ValueError("pass either service or services, not both")
        if services is not None:
            if not services:
                raise ValueError("services must not be empty")
            self._service: CanteenReportService | None = None
            self._services: dict[str, CanteenReportService] | None = dict(services)
        elif service is not None:
            self._service = service
            self._services = None
        else:
            raise ValueError("service or services is required")
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="canteen-report"
        )
        self._tasks: dict[str, _TaskRecord] = {}
        self._lock = threading.Lock()

    def _service_for_canteen(self, canteen_id: str) -> CanteenReportService:
        if self._services is None:
            if self._service is None:
                raise NotFoundError(f"unknown canteen: {canteen_id}")
            self._service.ensure_canteen(canteen_id)
            return self._service
        service = self._services.get(canteen_id)
        if service is None:
            raise NotFoundError(f"unknown canteen: {canteen_id}")
        return service

    def _service_for_report(self, report_id: str) -> CanteenReportService:
        if self._services is None:
            if self._service is None:
                raise NotFoundError(f"unknown canteen report: {report_id}")
            return self._service
        for service in self._services.values():
            try:
                service.get(report_id)
            except NotFoundError:
                continue
            return service
        raise NotFoundError(f"unknown canteen report: {report_id}")

    def start(self, canteen_id: str, *, minimize_cost: bool = False) -> CanteenTaskView:
        self._service_for_canteen(canteen_id)
        task = _TaskRecord(
            id=f"ctask-{uuid.uuid4().hex[:8]}",
            canteen_id=canteen_id,
            status="queued",
            created_at=datetime.now(UTC),
            minimize_cost=minimize_cost,
        )
        with self._lock:
            self._tasks[task.id] = task
        self._executor.submit(self._run, task.id)
        return task.view()

    def start_recalculation(
        self,
        report_id: str,
        request: CanteenRecalculationRequest,
    ) -> CanteenTaskView:
        """Validate synchronously, then queue a recalculation task.

        Validation errors and unknown reports are raised before any task is
        recorded or submitted, so rejected requests leave no state behind.
        """
        service = self._service_for_report(report_id)
        prepared = service.prepare_recalculation(report_id, request)
        task = _TaskRecord(
            id=f"ctask-{uuid.uuid4().hex[:8]}",
            canteen_id=prepared.base_report.canteen_id,
            status="queued",
            created_at=datetime.now(UTC),
            kind="recalculate",
            source_report_id=report_id,
            recalc_request=request,
        )
        with self._lock:
            self._tasks[task.id] = task
        self._executor.submit(self._run_recalculation, task.id, prepared)
        return task.view()

    def _run(self, task_id: str) -> None:
        record = self._tasks[task_id]
        canteen_id = record.canteen_id
        minimize_cost = record.minimize_cost
        service = self._service_for_canteen(canteen_id)
        if minimize_cost:

            def run_cost_optimized(should_cancel: Callable[[], bool]) -> CanteenReport:
                return service.generate(
                    canteen_id,
                    should_cancel=should_cancel,
                    minimize_cost=True,
                )

            self._run_task(task_id, run_cost_optimized)
            return

        def run_default(should_cancel: Callable[[], bool]) -> CanteenReport:
            return service.generate(canteen_id, should_cancel=should_cancel)

        self._run_task(task_id, run_default)

    def _run_recalculation(
        self,
        task_id: str,
        prepared: PreparedCanteenRecalculation,
    ) -> None:
        service = self._service_for_canteen(prepared.base_report.canteen_id)
        self._run_task(
            task_id,
            lambda should_cancel: service.recalculate(
                prepared.base_report.id,
                prepared.request,
                prepared=prepared,
                should_cancel=should_cancel,
            ),
        )

    def _run_task(
        self,
        task_id: str,
        runner: Callable[[Callable[[], bool]], CanteenReport],
    ) -> None:
        with self._lock:
            task = self._tasks[task_id]
            if task.cancel_event.is_set():
                task.status = "cancelled"
                task.finished_at = datetime.now(UTC)
                return
            task.status = "running"
            task.started_at = datetime.now(UTC)
        try:
            report = runner(task.cancel_event.is_set)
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
        self._service_for_canteen(canteen_id)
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
        if task.kind == "recalculate":
            if task.source_report_id is None or task.recalc_request is None:
                raise ValidationError("recalculation task is missing its request")
            return self.start_recalculation(task.source_report_id, task.recalc_request)
        return self.start(task.canteen_id, minimize_cost=task.minimize_cost)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)