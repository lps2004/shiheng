"""JSON extraction helpers for LLM outputs."""

from __future__ import annotations

import json
from typing import Any

from shiheng.shared.errors import AIOutputInvalidError


def parse_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object, tolerating markdown fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise AIOutputInvalidError("LLM response does not contain a JSON object")
    try:
        payload = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AIOutputInvalidError(f"invalid JSON from LLM: {exc}") from exc
    if not isinstance(payload, dict):
        raise AIOutputInvalidError("LLM JSON must be an object")
    return payload