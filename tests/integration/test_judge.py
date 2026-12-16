from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from shiheng.ai.fake import FakeLLMClient
from shiheng.ai.judge import JudgeService
from shiheng.ai.prompts import JUDGE_RUBRIC_VERSION
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.shared.errors import AIOutputInvalidError

_DIMENSIONS = (
    "clarity",
    "actionability",
    "evidence_support",
    "conciseness",
    "no_hallucination",
)


def _judge_json(
    *,
    missing: str | None = None,
    duplicate: str | None = None,
    score: int = 4,
) -> str:
    dimensions = list(_DIMENSIONS)
    if missing:
        dimensions.remove(missing)
    if duplicate:
        dimensions = [duplicate, *dimensions]
        dimensions = dimensions[:5]
    return json.dumps(
        {
            "scores": [
                {
                    "dimension": dimension,
                    "score": score,
                    "rationale": f"{dimension} 符合 rubric 条目",
                }
                for dimension in dimensions
            ]
        },
        ensure_ascii=False,
    )


@contextmanager
def _service(llm: FakeLLMClient) -> Iterator[tuple[JudgeService, SqlAlchemyAIRunRepository]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-judge-int-", dir=Path("tests")))
    database = Database(f"sqlite:///{temp_dir / 'judge.db'}")
    database.create_all()
    try:
        runs = SqlAlchemyAIRunRepository(database)
        yield JudgeService(llm=llm, runs=runs), runs
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def _score(service: JudgeService, sample_id: str = "judge-001") -> Any:
    return service.score(
        sample_id=sample_id,
        question="成年人每天食盐摄入上限是多少克？",
        sections=[
            {
                "title": "食盐摄入",
                "claims": [
                    {
                        "text": "成年人每天食盐摄入不超过5g。",
                        "citation_ids": ["gd-nut-06"],
                    }
                ],
            }
        ],
        evidence=[
            {
                "id": "gd-nut-06",
                "title": "少盐少油，控糖限酒",
                "text": "成年人每天摄入食盐不超过5g。",
            }
        ],
    )


def test_judge_returns_five_scores_and_records_run() -> None:
    fake = FakeLLMClient([_judge_json()])
    with _service(fake) as (service, runs):
        result = _score(service)
        assert result.sample_id == "judge-001"
        assert [score.dimension for score in result.scores] == list(_DIMENSIONS)
        assert all(score.score == 4 for score in result.scores)
        assert all(score.rubric_version == JUDGE_RUBRIC_VERSION for score in result.scores)
        assert result.meta.source == "llm"
        assert result.meta.run_id.startswith("airun-")
        recent = runs.list_recent(5)
        assert len(recent) == 1
        assert recent[0].kind == "judge"
        assert recent[0].plan_id is None
        prompt_payload = json.loads(fake.calls[0][1])
        assert prompt_payload["sample"]["evidence"][0]["id"] == "gd-nut-06"
        assert "verification" not in prompt_payload["sample"]


def test_judge_retries_invalid_output_missing_dimension() -> None:
    fake = FakeLLMClient(
        [
            _judge_json(missing="conciseness"),
            _judge_json(score=5),
        ]
    )
    with _service(fake) as (service, runs):
        result = _score(service)
        assert all(score.score == 5 for score in result.scores)
        assert len(fake.calls) == 2
        assert len(runs.list_recent(5)) == 1


def test_judge_skips_after_two_invalid_outputs() -> None:
    fake = FakeLLMClient(
        [
            _judge_json(duplicate="clarity"),
            _judge_json(missing="no_hallucination"),
        ]
    )
    with _service(fake) as (service, runs):
        with pytest.raises(AIOutputInvalidError):
            _score(service)
        assert len(fake.calls) == 2
        assert runs.list_recent(5) == []