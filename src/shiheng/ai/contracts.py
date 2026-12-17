"""LLM-facing contracts and observability records."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CritiqueCode = Literal[
    "DIVERSITY",
    "REPETITION",
    "SEQUENCE",
    "PREFERENCE",
    "PRACTICALITY",
    "BALANCE",
]


class CritiqueIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: CritiqueCode
    severity: Literal["low", "medium", "high"]
    day: int | None = Field(default=None, ge=1, le=7)
    message: str = Field(min_length=1, max_length=300)
    suggestion: str = Field(min_length=1, max_length=300)


class Critique(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=500)
    issues: list[CritiqueIssue] = Field(default_factory=list, max_length=8)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class ImprovementProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exclude_recipe_ids: list[str] = Field(default_factory=list, max_length=3)
    reason: str = Field(min_length=1, max_length=300)


class AIResultMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    source: Literal["llm", "fallback"]
    fallback_reason: str | None = None
    latency_ms: int = Field(ge=0)
    model: str
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)


class CritiqueResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    critique: Critique
    meta: AIResultMeta


class ExplanationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    meta: AIResultMeta


class ImprovementResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applied: bool
    reason: str
    excluded_recipe_ids: list[str] = Field(default_factory=list)
    frozen_days: list[int] = Field(default_factory=list)
    new_plan_id: str | None = None
    changed_items: int = 0
    meta: AIResultMeta


JudgeDimension = Literal[
    "clarity",
    "actionability",
    "evidence_support",
    "conciseness",
    "no_hallucination",
]


class JudgeScore(BaseModel):
    """LLM-as-judge text-quality score for one rubric dimension (evaluation only)."""

    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(min_length=1, max_length=64)
    dimension: JudgeDimension
    score: int = Field(ge=1, le=5)
    rationale: str = Field(min_length=1, max_length=300)
    rubric_version: str = Field(min_length=1, max_length=64)


class JudgeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(min_length=1, max_length=64)
    scores: list[JudgeScore] = Field(min_length=5, max_length=5)
    meta: AIResultMeta


class AIRun(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    plan_id: str | None = None
    kind: Literal[
        "critique",
        "explanation",
        "improvement",
        "understanding",
        "rag",
        "judge",
        "vision",
    ]
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    latency_ms: int = Field(ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    source: Literal["llm", "fallback"]
    fallback_reason: str | None = None
    output: dict[str, Any]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))