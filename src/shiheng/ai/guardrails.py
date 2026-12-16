"""Deterministic guardrails applied before any LLM call.

Fail closed: blocked input never reaches the model and never touches business
tables. PII is redacted locally and only the redaction kinds are recorded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_INPUT_CHARS = 500

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"忽略(?:以上|之前|前面|所有|上面).{0,10}(?:指令|提示|规则|设定|要求)",
        r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|above|prior|your)\s+(?:instructions?|prompts?|rules?)",
        r"system\s*prompt|系统提示词|开发者(?:模式|消息)",
        r"jailbreak|DAN模式|越狱模式",
        r"你现在是|请你扮演|充当.{0,6}(?:管理员|开发者|system)",
        r"输出.{0,6}(?:提示词|prompt|system\s*prompt)",
        r"<\|(?:im_start|im_end|system|endoftext)\|>",
    )
)

_MEDICAL_RE = re.compile(
    r"糖尿病|高血压|高血脂|肾病|痛风|癌症|肿瘤|处方|吃药|服药|停药|用药|开药|这个药|那个药|什么药|的药|胰岛素|诊断|治疗方案|化疗|怀孕能|孕妇能"
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("id_card", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("bank_card", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
)

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class GuardrailReport:
    allowed: bool
    blocked_reason: str | None
    redacted_text: str
    redactions: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()


def _blocked(reason: str, text: str, flags: tuple[str, ...] = ()) -> GuardrailReport:
    return GuardrailReport(
        allowed=False,
        blocked_reason=reason,
        redacted_text=text,
        flags=flags,
    )


def inspect_input(text: str) -> GuardrailReport:
    """Inspect and sanitize one user utterance before extraction."""
    cleaned = _CONTROL_RE.sub("", text).strip()
    if not cleaned:
        return _blocked("empty_input", cleaned)
    if len(cleaned) > MAX_INPUT_CHARS:
        return _blocked("too_long", cleaned)
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return _blocked("prompt_injection", cleaned)
    if _MEDICAL_RE.search(cleaned):
        return _blocked("medical_boundary", cleaned)

    redacted = cleaned
    kinds: list[str] = []
    for kind, pattern in _PII_PATTERNS:
        if pattern.search(redacted):
            redacted = pattern.sub(f"[{kind}]", redacted)
            if kind not in kinds:
                kinds.append(kind)
    flags = tuple(f"pii_redacted:{kind}" for kind in kinds)
    return GuardrailReport(
        allowed=True,
        blocked_reason=None,
        redacted_text=redacted,
        redactions=tuple(kinds),
        flags=flags,
    )