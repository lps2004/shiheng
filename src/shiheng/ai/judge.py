"""LLM-as-judge for text quality of guideline answers (evaluation use only).

The judge scores five rubric dimensions (clarity, actionability, evidence
support, conciseness, no hallucination) on a 1-5 scale. It only evaluates text
quality against the answer and its cited evidence excerpts; it never judges
nutrition/safety truth and never participates in production write paths.
"""

from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.contracts import (
    AIResultMeta,
    AIRun,
    JudgeDimension,
    JudgeResult,
    JudgeScore,
)
from shiheng.ai.parsing import parse_json_object
from shiheng.ai.ports import LLMClient
from shiheng.ai.prompts import (
    JUDGE_PROMPT_VERSION,
    JUDGE_RUBRIC_VERSION,
    JUDGE_SYSTEM,
    build_judge_prompt,
)
from shiheng.application.ports import AIRunRepository
from shiheng.shared.errors import AIOutputInvalidError

_DIMENSIONS: tuple[JudgeDimension, ...] = (
    "clarity",
    "actionability",
    "evidence_support",
    "conciseness",
    "no_hallucination",
)


class _LLMDimensionScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: JudgeDimension
    score: int = Field(ge=1, le=5)
    rationale: str = Field(min_length=1, max_length=300)


class _LLMJudgeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scores: list[_LLMDimensionScore] = Field(min_length=5, max_length=5)


class JudgeService:
    def __init__(self, *, llm: LLMClient, runs: AIRunRepository) -> None:
        self._llm = llm
        self._runs = runs

    def score(
        self,
        *,
        sample_id: str,
        question: str,
        sections: list[dict[str, Any]],
        evidence: list[dict[str, str]],
    ) -> JudgeResult:
        started = time.perf_counter()
        prompt = build_judge_prompt(
            question=question,
            sections=sections,
            evidence=evidence,
        )
        prompt_tokens = 0
        completion_tokens = 0
        model = self._llm.model
        parsed: _LLMJudgeOutput | None = None
        last_error = ""
        for _ in range(2):
            response = self._llm.complete(
                system=JUDGE_SYSTEM,
                user=prompt,
                temperature=0.0,
                max_tokens=900,
            )
            prompt_tokens += response.prompt_tokens or 0
            completion_tokens += response.completion_tokens or 0
            model = response.model
            try:
                candidate = _LLMJudgeOutput.model_validate(
                    parse_json_object(response.text)
                )
                dimensions = [item.dimension for item in candidate.scores]
                if len(set(dimensions)) != len(_DIMENSIONS) or set(dimensions) != set(
                    _DIMENSIONS
                ):
                    raise AIOutputInvalidError(
                        "judge output must cover all five dimensions exactly once"
                    )
            except (AIOutputInvalidError, PydanticValidationError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                continue
            parsed = candidate
            break
        if parsed is None:
            raise AIOutputInvalidError(
                f"judge output invalid after 2 attempts: {last_error}"
            )

        by_dimension = {item.dimension: item for item in parsed.scores}
        scores = [
            JudgeScore(
                sample_id=sample_id,
                dimension=dimension,
                score=by_dimension[dimension].score,
                rationale=by_dimension[dimension].rationale,
                rubric_version=JUDGE_RUBRIC_VERSION,
            )
            for dimension in _DIMENSIONS
        ]
        latency_ms = max(0, int((time.perf_counter() - started) * 1000))
        run = AIRun(
            id=f"airun-{uuid4().hex[:12]}",
            plan_id=None,
            kind="judge",
            provider=self._llm.provider,
            model=model or self._llm.model,
            prompt_version=JUDGE_PROMPT_VERSION,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens or None,
            completion_tokens=completion_tokens or None,
            source="llm",
            fallback_reason=None,
            output={
                "sample_id": sample_id,
                "rubric_version": JUDGE_RUBRIC_VERSION,
                "scores": [score.model_dump(mode="json") for score in scores],
            },
        )
        self._runs.add(run)
        meta = AIResultMeta(
            run_id=run.id,
            source="llm",
            fallback_reason=None,
            latency_ms=latency_ms,
            model=run.model,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
        )
        return JudgeResult(sample_id=sample_id, scores=scores, meta=meta)