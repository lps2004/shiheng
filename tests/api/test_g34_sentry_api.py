from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import sentry_sdk
from fastapi.testclient import TestClient

from shiheng.api import observability
from shiheng.api.config import Settings
from shiheng.api.main import create_app


class _NoopTransport(sentry_sdk.transport.Transport):
    def capture_envelope(self, envelope: Any) -> None:
        return None


@contextmanager
def _temp_settings(*, sentry_dsn: str = "") -> Iterator[Settings]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g34-api-", dir=Path("tests")))
    try:
        yield Settings(
            database_url=f"sqlite:///{temp_dir / 'api.db'}",
            auto_create_tables=True,
            default_time_limit_s=3.0,
            solver_workers=1,
            sentry_dsn=sentry_dsn,
            sentry_environment="test",
            sentry_release="shiheng@test",
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture(autouse=True)
def _reset_sentry() -> Iterator[None]:
    sentry_sdk.get_global_scope().set_client(None)
    yield
    sentry_sdk.get_global_scope().set_client(None)


def test_create_app_without_dsn_does_not_initialize_sentry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_init(**kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(observability.sentry_sdk, "init", fake_init)

    with _temp_settings() as settings:
        app = create_app(settings)
        with TestClient(app) as client:
            assert client.get("/healthz").status_code == 200

    assert calls == []


def test_unhandled_fastapi_exception_is_captured_and_scrubbed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []
    real_init = sentry_sdk.init

    def capture_init(*args: Any, **kwargs: Any) -> None:
        scrub = kwargs["before_send"]

        def capture_event(event: dict[str, Any], hint: dict[str, Any]) -> None:
            scrubbed = scrub(event, hint)
            assert scrubbed is not None
            captured.append(scrubbed)
            return None

        kwargs["before_send"] = capture_event
        kwargs["transport"] = _NoopTransport()
        real_init(*args, **kwargs)

    monkeypatch.setattr(observability.sentry_sdk, "init", capture_init)

    with _temp_settings(sentry_dsn="https://public@example.invalid/1") as settings:
        app = create_app(settings)

        @app.api_route(
            "/api/v1/shared/plans/{token}/_g34_boom", methods=["GET", "POST"]
        )
        async def g34_boom(token: str) -> None:
            raise RuntimeError("g34 boom")

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/api/v1/shared/plans/share-token-SECRET/_g34_boom?token=QUERY-SECRET",
                headers={
                    "Authorization": "Bearer AUTH-SECRET",
                    "Cookie": "session=COOKIE-SECRET",
                    "X-Api-Key": "APIKEY-SECRET",
                    "X-Trace": "keep-me",
                },
                json={"secret": "BODY-SECRET"},
            )

    assert response.status_code == 500
    events = [event for event in captured if isinstance(event.get("request"), dict)]
    assert events, f"no HTTP exception event captured: {captured!r}"
    event = events[0]
    request = event["request"]

    assert request["url"].endswith("/api/v1/shared/plans/[redacted]/_g34_boom")
    headers = {key.lower(): value for key, value in request["headers"].items()}
    assert headers["authorization"] == "[redacted]"
    assert headers["cookie"] == "[redacted]"
    assert headers["x-api-key"] == "[redacted]"
    assert headers["x-trace"] == "keep-me"
    assert "query_string" not in request
    assert "data" not in request
    assert "cookies" not in request
    assert "user" not in event

    payload = json.dumps(event)
    assert "share-token-SECRET" not in payload
    assert "QUERY-SECRET" not in payload
    assert "AUTH-SECRET" not in payload
    assert "COOKIE-SECRET" not in payload
    assert "APIKEY-SECRET" not in payload
    assert "BODY-SECRET" not in payload