"""Deterministic unit tests for the in-process canteen task manager."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from shiheng.application.canteen_report_service import (
    CanteenTaskManager,
    TaskCancelled,
)
from shiheng.shared.errors import NotFoundError


class FakeService:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = 0
        self.fail_next = False

    def ensure_canteen(self, canteen_id: str) -> None:
        if canteen_id != "canteen-800":
            raise NotFoundError(f"unknown canteen: {canteen_id}")

    def generate(self, canteen_id: str, *, should_cancel=None):
        self.calls += 1
        self.started.set()
        self.release.wait(5)
        if should_cancel is not None and should_cancel():
            raise TaskCancelled()
        if self.fail_next:
            raise RuntimeError("solver exploded")
        return SimpleNamespace(id=f"creport-{self.calls}")


def _wait_status(manager: CanteenTaskManager, task_id: str, wanted: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        view = manager.get(task_id)
        if view.status == wanted:
            return view
        time.sleep(0.01)
    raise AssertionError(f"task {task_id} never reached {wanted}: {manager.get(task_id)}")


def test_cancel_running_task_discards_result_then_retry_succeeds() -> None:
    service = FakeService()
    manager = CanteenTaskManager(service)  # type: ignore[arg-type]
    try:
        task = manager.start("canteen-800")
        assert service.started.wait(2)
        assert manager.get(task.id).status == "running"

        cancelled = manager.cancel(task.id)
        assert cancelled.status == "cancelled"
        service.release.set()
        time.sleep(0.1)
        after = manager.get(task.id)
        assert after.status == "cancelled"
        assert after.report_id is None

        retried = manager.retry(task.id)
        assert retried.id != task.id
        done = _wait_status(manager, retried.id, "succeeded")
        assert done.report_id == "creport-2"
    finally:
        manager.shutdown()


def test_failed_task_records_error_and_can_be_retried() -> None:
    service = FakeService()
    service.fail_next = True
    service.release.set()
    manager = CanteenTaskManager(service)  # type: ignore[arg-type]
    try:
        task = manager.start("canteen-800")
        failed = _wait_status(manager, task.id, "failed")
        assert "solver exploded" in (failed.error or "")
        assert failed.report_id is None

        service.fail_next = False
        retried = manager.retry(task.id)
        assert retried.id != task.id
        done = _wait_status(manager, retried.id, "succeeded")
        assert done.report_id
    finally:
        manager.shutdown()


def test_unknown_task_and_invalid_retry() -> None:
    manager = CanteenTaskManager(FakeService())  # type: ignore[arg-type]
    try:
        with pytest.raises(NotFoundError):
            manager.get("ctask-nope")
        with pytest.raises(NotFoundError):
            manager.cancel("ctask-nope")
        with pytest.raises(NotFoundError):
            manager.retry("ctask-nope")
        with pytest.raises(NotFoundError):
            manager.start("nope")
    finally:
        manager.shutdown()