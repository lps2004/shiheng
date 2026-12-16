from __future__ import annotations

import csv
import json
import shutil
import statistics
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from shiheng.evaluation import g13_stability


@pytest.fixture
def work_dir() -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix="shiheng-g13-", dir=Path("tests")))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _run_document(
    answered_rate: float, refusal_rate: float, faithfulness: float = 100.0
) -> dict[str, Any]:
    return {
        "manifest": {"model": "fake"},
        "summary": {
            "errors": 0,
            "answerable": {
                "answered_rate_pct": answered_rate,
                "false_refusal_rate_pct": round(100.0 - answered_rate, 2),
                "retrieval_hit_at_5_pct": 100.0,
                "retrieval_hit_at_1_pct": 94.29,
            },
            "faithfulness": {
                "faithfulness_pct": faithfulness,
                "citation_accuracy_pct": 100.0,
                "hallucination_rate_pct": round(100.0 - faithfulness, 2),
                "raw_llm_claim_support_pct": 99.0,
                "raw_llm_citation_valid_pct": 98.0,
            },
            "insufficient": {
                "refusal_rate_pct": refusal_rate,
                "false_answer_rate_pct": round(100.0 - refusal_rate, 2),
            },
            "latency_ms": {"p50": 1000, "p95": 2000, "mean": 1200.0},
        },
    }


def _case(rows: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    return [{"id": case_id, "kind": kind, "status": status} for case_id, kind, status in rows]


def test_aggregate_runs_computes_variance_and_case_stability() -> None:
    documents = [
        _run_document(97.14, 100.0, 100.0),
        _run_document(95.71, 100.0, 98.0),
        _run_document(97.14, 100.0, 100.0),
    ]
    case_runs = [
        _case([("a1", "answerable", "answered"), ("a2", "answerable", "answered"), ("i1", "insufficient", "refused")]),
        _case([("a1", "answerable", "answered"), ("a2", "answerable", "refused"), ("i1", "insufficient", "refused")]),
        _case([("a1", "answerable", "answered"), ("a2", "answerable", "answered"), ("i1", "insufficient", "refused")]),
    ]
    aggregate = g13_stability.aggregate_runs(documents, case_runs)
    values = [97.14, 95.71, 97.14]
    answered = aggregate["metrics"]["answerable_answered_rate_pct"]
    assert answered["values"] == values
    assert answered["mean"] == round(statistics.mean(values), 2)
    assert answered["std"] == round(statistics.stdev(values), 2)
    assert answered["min"] == 95.71
    assert answered["max"] == 97.14
    assert aggregate["metrics"]["faithfulness_pct"]["min"] == 98.0
    assert aggregate["repeats"] == 3
    stability = aggregate["case_stability"]
    assert stability["total_cases"] == 3
    assert stability["stable_pct"] == 66.67
    assert stability["answerable_answered_all"] == 1
    assert stability["answerable_answered_all_pct"] == 50.0
    assert stability["insufficient_refused_all"] == 1
    assert stability["insufficient_refused_all_pct"] == 100.0
    assert [item["id"] for item in stability["flaky_cases"]] == ["a2"]
    assert stability["flaky_cases"][0]["statuses"] == ["answered", "refused", "answered"]


def test_main_runs_each_model_and_writes_stability_artifacts(
    work_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, Path]] = []

    def fake_g10_main(argv: list[str]) -> int:
        out_dir = Path(argv[argv.index("--out-dir") + 1])
        model = argv[argv.index("--model") + 1]
        calls.append((model, out_dir))
        out_dir.mkdir(parents=True, exist_ok=True)
        document = _run_document(97.14, 100.0)
        (out_dir / "summary.json").write_text(
            json.dumps(document, ensure_ascii=False), encoding="utf-8"
        )
        cases = [
            {"id": "a1", "kind": "answerable", "status": "answered"},
            {"id": "i1", "kind": "insufficient", "status": "refused"},
        ]
        with (out_dir / "cases.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=["id", "kind", "status"])
            writer.writeheader()
            writer.writerows(cases)
        return 0

    monkeypatch.setattr(g13_stability.g10_eval, "main", fake_g10_main)
    code = g13_stability.main(
        [
            "--models",
            "qwen2.5:7b,qwen2.5:3b",
            "--repeats",
            "2",
            "--limit",
            "2",
            "--out-dir",
            str(work_dir),
        ]
    )
    assert code == 0
    assert [model for model, _ in calls].count("qwen2.5:7b") == 2
    assert [model for model, _ in calls].count("qwen2.5:3b") == 2
    report = json.loads((work_dir / "stability_summary.json").read_text(encoding="utf-8"))
    assert report["baseline_model"] == "qwen2.5:7b"
    assert report["models"] == ["qwen2.5:7b", "qwen2.5:3b"]
    assert report["repeats_requested"] == 2
    assert report["case_count"] == 2
    assert report["failures"] == []
    assert report["model_summaries"]["qwen2.5:7b"]["metrics"][
        "answerable_answered_rate_pct"
    ]["mean"] == 97.14
    assert report["model_summaries"]["qwen2.5:3b"]["metrics"][
        "insufficient_refusal_rate_pct"
    ]["mean"] == 100.0
    assert (
        report["comparison"]["qwen2.5:3b"]["delta_mean_vs_baseline"][
            "answerable_answered_rate_pct"
        ]
        == 0.0
    )
    assert (work_dir / "metric_stability.csv").exists()
    assert (
        work_dir / "runs" / "qwen2.5_7b" / "run-1" / "summary.json"
    ).exists()


def test_run_matrix_records_failures_and_returns_nonzero(
    work_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_g10_main(argv: list[str]) -> int:
        model = argv[argv.index("--model") + 1]
        if model == "broken-model":
            raise RuntimeError("model missing")
        out_dir = Path(argv[argv.index("--out-dir") + 1])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "summary.json").write_text(
            json.dumps(_run_document(97.14, 100.0), ensure_ascii=False),
            encoding="utf-8",
        )
        with (out_dir / "cases.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=["id", "kind", "status"])
            writer.writeheader()
            writer.writerow({"id": "a1", "kind": "answerable", "status": "answered"})
        return 0

    monkeypatch.setattr(g13_stability.g10_eval, "main", fake_g10_main)
    code = g13_stability.main(
        [
            "--models",
            "qwen2.5:7b,broken-model",
            "--repeats",
            "1",
            "--out-dir",
            str(work_dir),
        ]
    )
    assert code == 1
    report = json.loads((work_dir / "stability_summary.json").read_text(encoding="utf-8"))
    assert len(report["failures"]) == 1
    assert report["failures"][0]["model"] == "broken-model"
    assert "model missing" in report["failures"][0]["error"]
    assert report["model_summaries"]["qwen2.5:7b"]["repeats"] == 1
    assert report["model_summaries"]["broken-model"]["repeats"] == 0