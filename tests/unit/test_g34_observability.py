from __future__ import annotations

import json
from typing import Any

import pytest
import sentry_sdk

from shiheng.api import observability
from shiheng.api.config import Settings


def test_settings_reads_sentry_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHIHENG_SENTRY_DSN", "https://public@example.invalid/1")
    monkeypatch.setenv("SHIHENG_SENTRY_ENVIRONMENT", "staging")
    monkeypatch.setenv("SHIHENG_SENTRY_RELEASE", "shiheng@1.2.3")
    monkeypatch.setenv("SHIHENG_SENTRY_TRACES_SAMPLE_RATE", "0.25")

    settings = Settings.from_env()

    assert settings.sentry_dsn == "https://public@example.invalid/1"
    assert settings.sentry_environment == "staging"
    assert settings.sentry_release == "shiheng@1.2.3"
    assert settings.sentry_traces_sample_rate == 0.25


def test_settings_defaults_disable_sentry(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "SHIHENG_SENTRY_DSN",
        "SHIHENG_SENTRY_ENVIRONMENT",
        "SHIHENG_SENTRY_RELEASE",
        "SHIHENG_SENTRY_TRACES_SAMPLE_RATE",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = Settings.from_env()

    assert settings.sentry_dsn == ""
    assert settings.sentry_environment == "development"
    assert settings.sentry_release is None
    assert settings.sentry_traces_sample_rate == 0.0


def test_init_sentry_disabled_without_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_init(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("sentry_sdk.init must not be called without a DSN")

    monkeypatch.setattr(observability.sentry_sdk, "init", fail_init)

    assert observability.init_sentry(Settings()) is False


def test_init_sentry_passes_privacy_options(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, Any]] = []

    def fake_init(**kwargs: Any) -> None:
        captured.append(kwargs)

    monkeypatch.setattr(observability.sentry_sdk, "init", fake_init)
    settings = Settings(
        sentry_dsn="https://public@example.invalid/1",
        sentry_environment="staging",
        sentry_release="shiheng@1.2.3",
        sentry_traces_sample_rate=0.25,
    )

    assert observability.init_sentry(settings) is True

    assert len(captured) == 1
    options = captured[0]
    assert options["dsn"] == "https://public@example.invalid/1"
    assert options["environment"] == "staging"
    assert options["release"] == "shiheng@1.2.3"
    assert options["traces_sample_rate"] == 0.25
    assert "send_default_pii" not in options
    assert options["max_request_body_size"] == "never"
    data_collection = options["data_collection"]
    assert data_collection["user_info"] is False
    assert data_collection["cookies"] == {"mode": "off"}
    assert data_collection["http_headers"] == {
        "request": {"mode": "allowlist", "terms": ["user-agent", "x-trace"]}
    }
    assert data_collection["http_bodies"] == []
    assert data_collection["url_query_params"] == {"mode": "off"}
    assert data_collection["gen_ai"] == {"inputs": False, "outputs": False}
    assert data_collection["mcp"] == {"inputs": False, "outputs": False}
    assert data_collection["database_query_data"] is False
    assert data_collection["queues"] is False
    assert data_collection["stack_frame_variables"] is False
    assert data_collection["frame_context_lines"] == 0
    assert options["before_send"] is observability.scrub_sentry_event
    assert options["before_send_span"] is observability.scrub_sentry_span
    assert options["before_breadcrumb"] is observability.scrub_sentry_breadcrumb


def test_init_sentry_rejects_invalid_sample_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_init(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("sentry_sdk.init must not be called for invalid settings")

    monkeypatch.setattr(observability.sentry_sdk, "init", fail_init)

    with pytest.raises(ValueError, match="sentry_traces_sample_rate"):
        observability.init_sentry(
            Settings(
                sentry_dsn="https://public@example.invalid/1",
                sentry_traces_sample_rate=1.5,
            )
        )


def test_scrub_sentry_event_redacts_tokens_headers_body_and_user() -> None:
    event: dict[str, Any] = {
        "request": {
            "url": "https://example.test/api/v1/shared/plans/TOKEN123/export.pdf?token=QS",
            "query_string": "token=QS",
            "headers": {
                "Authorization": "Bearer AUTH-SECRET",
                "Cookie": "session=COOKIE-SECRET",
                "X-Api-Key": "APIKEY-SECRET",
                "User-Agent": "shiheng-tests",
            },
            "data": {"secret": "BODY-SECRET"},
            "cookies": {"session": "COOKIE-SECRET"},
        },
        "user": {"email": "person@example.test"},
        "breadcrumbs": {
            "values": [
                {
                    "message": "GET /shared/plans/TOKEN123",
                    "data": {
                        "url": "/api/v1/shared/plans/TOKEN123?token=QS",
                        "headers": {"Authorization": "Bearer AUTH-SECRET"},
                    },
                }
            ]
        },
        "extra": {
            "nested": {"token": "EXTRA-TOKEN-SECRET", "url": "/shared/plans/TOKEN123"},
            "note": "share TOKEN123",
        },
    }

    scrubbed = observability.scrub_sentry_event(event, {})

    assert scrubbed["request"]["url"] == (
        "https://example.test/api/v1/shared/plans/[redacted]/export.pdf"
    )
    assert "query_string" not in scrubbed["request"]
    assert "data" not in scrubbed["request"]
    assert "cookies" not in scrubbed["request"]
    headers = scrubbed["request"]["headers"]
    assert headers["Authorization"] == "[redacted]"
    assert headers["Cookie"] == "[redacted]"
    assert headers["X-Api-Key"] == "[redacted]"
    assert headers["User-Agent"] == "shiheng-tests"
    assert "user" not in scrubbed

    breadcrumb = scrubbed["breadcrumbs"]["values"][0]
    assert breadcrumb["message"] == "GET /shared/plans/[redacted]"
    assert breadcrumb["data"]["url"] == "/api/v1/shared/plans/[redacted]"
    assert breadcrumb["data"]["headers"]["Authorization"] == "[redacted]"

    payload = json.dumps(scrubbed)
    assert "TOKEN123" not in payload
    assert "AUTH-SECRET" not in payload
    assert "COOKIE-SECRET" not in payload
    assert "APIKEY-SECRET" not in payload
    assert "BODY-SECRET" not in payload
    assert "EXTRA-TOKEN-SECRET" not in payload
    assert "person@example.test" not in payload


def test_scrub_sentry_breadcrumb_handles_sensitive_data() -> None:
    breadcrumb: dict[str, Any] = {
        "category": "http",
        "message": "GET /api/v1/shared/plans/BREADCRUMB-TOKEN",
        "data": {
            "url": "https://example.test/shared/plans/BREADCRUMB-TOKEN?x=1",
            "method": "GET",
            "headers": {"Authorization": "Bearer AUTH-SECRET"},
        },
    }

    scrubbed = observability.scrub_sentry_breadcrumb(breadcrumb, {})

    payload = json.dumps(scrubbed)
    assert "BREADCRUMB-TOKEN" not in payload
    assert "AUTH-SECRET" not in payload
    assert scrubbed["data"]["method"] == "GET"
    assert scrubbed["data"]["headers"]["Authorization"] == "[redacted]"


def test_scrub_sentry_span_redacts_urls_and_sensitive_data() -> None:
    span: dict[str, Any] = {
        "description": "GET /shared/plans/SPAN-TOKEN",
        "data": {
            "url": "https://example.test/api/v1/shared/plans/SPAN-TOKEN?x=1",
            "headers": {"Authorization": "Bearer SPAN-AUTH"},
            "token": "SPAN-SECRET",
            "http.method": "GET",
        },
    }

    scrubbed = observability.scrub_sentry_span(span, {})

    payload = json.dumps(scrubbed)
    assert "SPAN-TOKEN" not in payload
    assert "SPAN-AUTH" not in payload
    assert "SPAN-SECRET" not in payload
    assert scrubbed["description"] == "GET /shared/plans/[redacted]"
    assert scrubbed["data"]["url"] == (
        "https://example.test/api/v1/shared/plans/[redacted]"
    )
    assert scrubbed["data"]["http.method"] == "GET"


def test_sentry_client_reset_cleanup_helper() -> None:
    sentry_sdk.get_global_scope().set_client(None)
    assert sentry_sdk.get_client().transport is None