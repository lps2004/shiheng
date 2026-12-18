"""Optional Sentry error reporting with path-token and PII scrubbing."""

from __future__ import annotations

import re
from typing import Any, cast

import sentry_sdk
from sentry_sdk.types import Event, Hint, SpanJSON

from shiheng.api.config import Settings

_SHARE_TOKEN_PATH = re.compile(r"(/shared/plans/)([^/?#]+)")
_SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x-auth-token",
        "proxy-authorization",
    }
)
_SENSITIVE_KEYS = _SENSITIVE_HEADERS | frozenset(
    {
        "token",
        "share_token",
        "password",
        "secret",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
    }
)


def scrub_sentry_text(value: str) -> str:
    return _SHARE_TOKEN_PATH.sub(r"\1[redacted]", value)


def _collect_share_tokens(value: object) -> set[str]:
    tokens: set[str] = set()
    if isinstance(value, str):
        tokens.update(match.group(2) for match in _SHARE_TOKEN_PATH.finditer(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            tokens.update(_collect_share_tokens(key))
            tokens.update(_collect_share_tokens(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            tokens.update(_collect_share_tokens(item))
    return tokens


def _scrub_text(value: str, tokens: frozenset[str]) -> str:
    scrubbed = scrub_sentry_text(value)
    for token in sorted(tokens, key=len, reverse=True):
        scrubbed = scrubbed.replace(token, "[redacted]")
    return scrubbed


def _scrub_url(value: str, tokens: frozenset[str]) -> str:
    without_fragment = value.split("#", 1)[0]
    without_query = without_fragment.split("?", 1)[0]
    return _scrub_text(without_query, tokens)


def _scrub_headers(headers: object, tokens: frozenset[str]) -> object:
    if isinstance(headers, dict):
        return {
            str(key): (
                "[redacted]"
                if str(key).lower() in _SENSITIVE_HEADERS
                else _scrub_value(item, tokens)
            )
            for key, item in headers.items()
        }
    if isinstance(headers, list):
        items: list[object] = []
        for item in headers:
            if (
                isinstance(item, (list, tuple))
                and len(item) == 2
                and str(item[0]).lower() in _SENSITIVE_HEADERS
            ):
                items.append([item[0], "[redacted]"])
            else:
                items.append(_scrub_value(item, tokens))
        return items
    return _scrub_value(headers, tokens)


def _scrub_value(value: object, tokens: frozenset[str]) -> object:
    if isinstance(value, str):
        return _scrub_text(value, tokens)
    if isinstance(value, dict):
        return {
            str(key): (
                "[redacted]"
                if str(key).lower() in _SENSITIVE_KEYS
                else _scrub_value(item, tokens)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_scrub_value(item, tokens) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub_value(item, tokens) for item in value)
    return value


def _scrub_breadcrumb(
    breadcrumb: dict[str, Any], tokens: frozenset[str]
) -> dict[str, Any]:
    result = dict(breadcrumb)
    if isinstance(result.get("message"), str):
        result["message"] = _scrub_text(result["message"], tokens)
    data = result.get("data")
    if isinstance(data, dict):
        scrubbed_data: dict[str, Any] = {}
        for key, value in data.items():
            key_str = str(key)
            lowered = key_str.lower()
            if lowered == "url" and isinstance(value, str):
                scrubbed_data[key_str] = _scrub_url(value, tokens)
            elif lowered == "headers":
                scrubbed_data[key_str] = _scrub_headers(value, tokens)
            elif lowered in _SENSITIVE_KEYS:
                scrubbed_data[key_str] = "[redacted]"
            else:
                scrubbed_data[key_str] = _scrub_value(value, tokens)
        result["data"] = scrubbed_data
    return result


def scrub_sentry_breadcrumb(
    breadcrumb: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    tokens = frozenset(_collect_share_tokens(breadcrumb))
    return _scrub_breadcrumb(breadcrumb, tokens)


def scrub_sentry_event(event: Event, _hint: Hint | None = None) -> Event | None:
    tokens = frozenset(_collect_share_tokens(event))
    result = cast("dict[str, Any]", event).copy()
    result.pop("user", None)
    request = result.get("request")
    if isinstance(request, dict):
        scrubbed_request = dict(request)
        url = scrubbed_request.get("url")
        if isinstance(url, str):
            scrubbed_request["url"] = _scrub_url(url, tokens)
        scrubbed_request.pop("query_string", None)
        scrubbed_request.pop("data", None)
        scrubbed_request.pop("cookies", None)
        if "headers" in scrubbed_request:
            scrubbed_request["headers"] = _scrub_headers(
                scrubbed_request["headers"], tokens
            )
        if "env" in scrubbed_request:
            scrubbed_request["env"] = _scrub_value(scrubbed_request["env"], tokens)
        result["request"] = scrubbed_request

    breadcrumbs = result.get("breadcrumbs")
    if isinstance(breadcrumbs, dict):
        values = breadcrumbs.get("values")
        if isinstance(values, list):
            result["breadcrumbs"] = {
                **breadcrumbs,
                "values": [
                    _scrub_breadcrumb(dict(item), tokens)
                    if isinstance(item, dict)
                    else _scrub_value(item, tokens)
                    for item in values
                ],
            }
    elif isinstance(breadcrumbs, list):
        result["breadcrumbs"] = [
            _scrub_breadcrumb(dict(item), tokens)
            if isinstance(item, dict)
            else _scrub_value(item, tokens)
            for item in breadcrumbs
        ]

    for key in ("extra", "contexts"):
        value = result.get(key)
        if isinstance(value, dict):
            result[key] = _scrub_value(value, tokens)
    scrubbed = _scrub_value(result, tokens)
    return cast("Event", scrubbed) if isinstance(scrubbed, dict) else cast("Event", result)


def scrub_sentry_span(span: SpanJSON, _hint: Hint | None = None) -> SpanJSON | None:
    tokens = frozenset(_collect_share_tokens(span))
    result = cast("dict[str, Any]", span).copy()
    if isinstance(result.get("description"), str):
        result["description"] = _scrub_text(result["description"], tokens)
    data = result.get("data")
    if isinstance(data, dict):
        scrubbed_data: dict[str, Any] = {}
        for key, value in data.items():
            key_str = str(key)
            lowered = key_str.lower()
            if lowered == "url" and isinstance(value, str):
                scrubbed_data[key_str] = _scrub_url(value, tokens)
            elif lowered == "headers":
                scrubbed_data[key_str] = _scrub_headers(value, tokens)
            elif lowered in _SENSITIVE_KEYS:
                scrubbed_data[key_str] = "[redacted]"
            else:
                scrubbed_data[key_str] = _scrub_value(value, tokens)
        result["data"] = scrubbed_data
    scrubbed = _scrub_value(result, tokens)
    return (
        cast("SpanJSON", scrubbed) if isinstance(scrubbed, dict) else cast("SpanJSON", result)
    )


def init_sentry(settings: Settings) -> bool:
    """Initialize Sentry only when a DSN is configured; return whether it was enabled."""
    dsn = settings.sentry_dsn.strip()
    if not dsn:
        return False
    rate = settings.sentry_traces_sample_rate
    if not 0.0 <= rate <= 1.0:
        raise ValueError("sentry_traces_sample_rate must be between 0 and 1")
    environment = settings.sentry_environment.strip() or "development"
    release = (settings.sentry_release or "").strip() or None
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        traces_sample_rate=rate,
        max_request_body_size="never",
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {
                "request": {
                    "mode": "allowlist",
                    "terms": ["user-agent", "x-trace"],
                }
            },
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "gen_ai": {"inputs": False, "outputs": False},
            "mcp": {"inputs": False, "outputs": False},
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        before_send=scrub_sentry_event,
        before_send_span=scrub_sentry_span,
        before_breadcrumb=scrub_sentry_breadcrumb,
    )
    return True