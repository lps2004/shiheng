from __future__ import annotations

import csv
import json
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from shiheng.ai.fake import FakeLLMClient
from shiheng.evaluation import g12_simulate_raters as sim_module
from shiheng.evaluation.g12_calibrate import DIMENSIONS, SIMULATED_RATER_PREFIX
from shiheng.evaluation.g12_judge import JudgeSample
from shiheng.evaluation.g12_simulate_raters import (
    SIMULATED_RATERS,
    SimulatedRaterService,
)
from shiheng.shared.errors import AIOutputInvalidError


@pytest.fixture
def work_dir() -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix="shiheng-g12-sim-", dir=Path("tests")))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _rating_json(*, score: int = 4, note: str = "回答清楚，证据基本可查") -> str:
    return json.dumps(
        {
            "scores": {dimension: score for dimension in DIMENSIONS},
            "note": note,
        },
        ensure_ascii=False,
    )


def _sample() -> JudgeSample:
    return JudgeSample(
        sample_id="judge-001",
        case_id="g10-001",
        question="成年人每天食盐摄入上限是多少克？",
        answer_text="【食盐摄入】\n- 成年人每天食盐摄入不超过5g。[gd-nut-06]",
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


def test_simulated_rater_scores_and_labels_ai_simulated() -> None:
    fake = FakeLLMClient([_rating_json(score=4)])
    service = SimulatedRaterService(llm=fake)
    profile = SIMULATED_RATERS[0]
    rating = service.score(profile=profile, sample=_sample())
    assert rating.rater_id.startswith(SIMULATED_RATER_PREFIX)
    assert rating.scores == {dimension: 4 for dimension in DIMENSIONS}
    assert rating.note.startswith("[AI-simulated; NOT a human rating]")
    assert "回答清楚" in rating.note
    system_prompt, user_prompt = fake.calls[0]
    assert "AI 模拟评审角色" in system_prompt
    assert "不是真实人类评分者" in system_prompt
    payload = json.loads(user_prompt)
    assert payload["task"] == "simulate_human_text_quality_rating"
    assert payload["sample"]["evidence"][0]["id"] == "gd-nut-06"
    assert "verification" not in payload["sample"]


def test_simulated_rater_retries_invalid_output() -> None:
    fake = FakeLLMClient(
        [
            json.dumps({"scores": {"clarity": 4}}, ensure_ascii=False),
            _rating_json(score=5),
        ]
    )
    service = SimulatedRaterService(llm=fake)
    rating = service.score(profile=SIMULATED_RATERS[1], sample=_sample())
    assert rating.scores["clarity"] == 5
    assert len(fake.calls) == 2


def test_simulated_rater_raises_after_max_attempts() -> None:
    fake = FakeLLMClient([_rating_json(score=6), _rating_json(score=0), "not json"])
    service = SimulatedRaterService(llm=fake)
    with pytest.raises(AIOutputInvalidError):
        service.score(profile=SIMULATED_RATERS[2], sample=_sample())
    assert len(fake.calls) == 3


def _write_answers(path: Path) -> None:
    record: dict[str, Any] = {
        "case_id": "g10-001",
        "kind": "answerable",
        "status": "answered",
        "question": "成年人每天食盐摄入上限是多少克？",
        "answer_text": "【食盐摄入】\n- 成年人每天食盐摄入不超过5g。[gd-nut-06]",
        "sections": _sample().sections,
        "citations": [
            {
                "id": "gd-nut-06",
                "title": "少盐少油，控糖限酒",
                "text": "成年人每天摄入食盐不超过5g。",
            }
        ],
    }
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")


def test_simulated_raters_cli_writes_labeled_csv_and_manifest(
    work_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = work_dir / "full_answers.jsonl"
    _write_answers(answers)
    fake = FakeLLMClient([_rating_json(score=3), _rating_json(score=4), _rating_json(score=5)])
    monkeypatch.setattr(sim_module, "OllamaChatClient", lambda **kwargs: fake)
    out_dir = work_dir / "sim"
    assert (
        sim_module.main(
            ["--answers", str(answers), "--out-dir", str(out_dir), "--count", "1"]
        )
        == 0
    )
    with (out_dir / "simulated_ratings.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3
    assert {row["rater_id"] for row in rows} == {profile.rater_id for profile in SIMULATED_RATERS}
    assert all(row["note"].startswith("[AI-simulated; NOT a human rating]") for row in rows)
    assert {int(row["clarity"]) for row in rows} == {3, 4, 5}
    manifest = json.loads((out_dir / "simulated_raters_manifest.json").read_text(encoding="utf-8"))
    assert manifest["ratings_written"] == 3
    assert manifest["failures"] == 0
    assert any("不是真实人工评分" in note for note in manifest["notes"])
    assert any("不得据此宣称" in note for note in manifest["notes"])
    out_text = capsys.readouterr().out
    assert json.loads(out_text[out_text.index("{") :])["ratings_written"] == 3