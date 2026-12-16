from __future__ import annotations

import csv
import json
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from shiheng.evaluation.g12_calibrate import (
    ASSISTANT_PROXY_RATER_PREFIX,
    DIMENSIONS,
    SIMULATED_RATER_PREFIX,
    bootstrap_ci,
    compute_calibration,
    main,
    spearman,
)


@pytest.fixture
def work_dir() -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix="shiheng-g12-cal-", dir=Path("tests")))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_spearman_handles_perfect_reverse_and_ties() -> None:
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    assert spearman([1, 1, 2], [5, 5, 9]) == pytest.approx(1.0)
    assert spearman([1, 1, 1], [1, 2, 3]) is None
    assert spearman([1], [1]) is None


def test_bootstrap_ci_is_bounded() -> None:
    xs = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    ys = [1.1, 2.0, 2.9, 4.2, 4.8, 6.1, 6.9, 8.2]
    ci = bootstrap_ci(xs, ys, resamples=200)
    assert ci is not None
    assert -1.0 <= ci[0] <= ci[1] <= 1.0
    assert ci[0] > 0.5


def test_compute_calibration_without_human_ratings_stays_unverified() -> None:
    judge = {
        (f"judge-{index:03d}", dimension): 4
        for index in range(1, 4)
        for dimension in DIMENSIONS
    }
    report = compute_calibration(judge, [], {"p1-judge-rubric-v1"})
    assert report["status"] == "awaiting_human_ratings"
    assert report["n_samples"] == 0
    assert report["overall"]["spearman"] is None
    assert report["overall"]["passed"] is None
    assert report["rubric_version"] == ["p1-judge-rubric-v1"]


def test_compute_calibration_with_human_ratings_computes_spearman() -> None:
    judge_scores: dict[tuple[str, str], int] = {}
    human_ratings: list[dict[str, object]] = []
    for index in range(1, 11):
        sample_id = f"judge-{index:03d}"
        base = 1 + (index % 5)
        for offset, dimension in enumerate(DIMENSIONS):
            score = min(5, max(1, base + (offset % 2)))
            judge_scores[(sample_id, dimension)] = score
        for rater_id, shift in (("R1", 0), ("R2", 0)):
            human_ratings.append(
                {
                    "sample_id": sample_id,
                    "rater_id": rater_id,
                    "scores": {
                        dimension: min(
                            5,
                            max(
                                1,
                                judge_scores[(sample_id, dimension)] + shift,
                            ),
                        )
                        for dimension in DIMENSIONS
                    },
                    "note": "",
                }
            )
    report = compute_calibration(
        judge_scores, human_ratings, {"p1-judge-rubric-v1"}
    )
    assert report["status"] == "calibrated"
    assert report["n_samples"] == 10
    assert report["n_raters"] == 2
    assert report["rater_ids"] == ["R1", "R2"]
    assert report["overall"]["spearman"] == pytest.approx(1.0)
    assert report["overall"]["passed"] is True
    assert report["overall"]["ci95"] == [1.0, 1.0]
    assert set(report["by_dimension"]) == set(DIMENSIONS)
    for dimension in DIMENSIONS:
        assert report["by_dimension"][dimension]["spearman"] == pytest.approx(1.0)
    assert report["disagreement_samples"] == []


def test_compute_calibration_simulated_ratings_never_passed() -> None:
    judge_scores: dict[tuple[str, str], int] = {}
    simulated_ratings: list[dict[str, object]] = []
    for index in range(1, 6):
        sample_id = f"judge-{index:03d}"
        for dimension in DIMENSIONS:
            judge_scores[(sample_id, dimension)] = 3 + index % 3
        simulated_ratings.append(
            {
                "sample_id": sample_id,
                "rater_id": f"{SIMULATED_RATER_PREFIX}1",
                "scores": {dimension: judge_scores[(sample_id, dimension)] for dimension in DIMENSIONS},
                "note": "[AI-simulated; NOT a human rating]",
            }
        )
    report = compute_calibration(
        judge_scores, simulated_ratings, {"p1-judge-rubric-v1"}, ratings_kind="simulated"
    )
    assert report["status"] == "simulated_ai_ratings"
    assert report["ratings_kind"] == "simulated_ai"
    assert report["is_real_human_calibration"] is False
    assert report["overall"]["spearman"] == pytest.approx(1.0)
    assert report["overall"]["passed"] is None
    assert report["overall"]["simulated_above_threshold"] is True
    assert report["by_dimension"]["clarity"]["passed"] is None
    assert any("不是真实人工评分" in note for note in report["notes"])


def test_calibrate_cli_rejects_simulated_ids_under_human_kind(
    work_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    judge_csv = work_dir / "ai_judge.csv"
    with judge_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sample_id", "dimension", "score", "rubric_version"]
        )
        writer.writeheader()
        for index in range(1, 4):
            for dimension in DIMENSIONS:
                writer.writerow(
                    {
                        "sample_id": f"judge-{index:03d}",
                        "dimension": dimension,
                        "score": 4,
                        "rubric_version": "p1-judge-rubric-v1",
                    }
                )
    ratings_csv = work_dir / "simulated_ratings.csv"
    with ratings_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "rater_id", *DIMENSIONS, "note"])
        writer.writeheader()
        for index in range(1, 4):
            writer.writerow(
                {
                    "sample_id": f"judge-{index:03d}",
                    "rater_id": f"{SIMULATED_RATER_PREFIX}1",
                    **{dimension: 4 for dimension in DIMENSIONS},
                    "note": "[AI-simulated; NOT a human rating]",
                }
            )
    with pytest.raises(SystemExit, match="simulated AI rater ids"):
        main(
            [
                "--judge-csv",
                str(judge_csv),
                "--ratings",
                str(ratings_csv),
                "--out",
                str(work_dir / "judge_calibration.json"),
            ]
        )
    assert not (work_dir / "judge_calibration.json").exists()


def test_calibrate_cli_simulated_kind_writes_labeled_report(
    work_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    judge_csv = work_dir / "ai_judge.csv"
    with judge_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sample_id", "dimension", "score", "rubric_version"]
        )
        writer.writeheader()
        for index in range(1, 6):
            for dimension in DIMENSIONS:
                writer.writerow(
                    {
                        "sample_id": f"judge-{index:03d}",
                        "dimension": dimension,
                        "score": 4,
                        "rubric_version": "p1-judge-rubric-v1",
                    }
                )
    ratings_csv = work_dir / "simulated_ratings.csv"
    with ratings_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "rater_id", *DIMENSIONS, "note"])
        writer.writeheader()
        for index in range(1, 6):
            writer.writerow(
                {
                    "sample_id": f"judge-{index:03d}",
                    "rater_id": f"{SIMULATED_RATER_PREFIX}1",
                    **{dimension: 4 for dimension in DIMENSIONS},
                    "note": "[AI-simulated; NOT a human rating]",
                }
            )
    out = work_dir / "judge_calibration_simulated.json"
    assert (
        main(
            [
                "--judge-csv",
                str(judge_csv),
                "--ratings",
                str(ratings_csv),
                "--ratings-kind",
                "simulated",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["status"] == "simulated_ai_ratings"
    assert report["overall"]["passed"] is None
    assert report["is_real_human_calibration"] is False
    assert report["n_samples"] == 5
    assert capsys.readouterr().out.startswith("{")


def test_compute_calibration_assistant_proxy_never_passed() -> None:
    judge_scores: dict[tuple[str, str], int] = {}
    proxy_ratings: list[dict[str, object]] = []
    for index in range(1, 6):
        sample_id = f"judge-{index:03d}"
        for dimension in DIMENSIONS:
            judge_scores[(sample_id, dimension)] = 3 + index % 3
        proxy_ratings.append(
            {
                "sample_id": sample_id,
                "rater_id": f"{ASSISTANT_PROXY_RATER_PREFIX}1",
                "scores": {dimension: judge_scores[(sample_id, dimension)] for dimension in DIMENSIONS},
                "note": "[AI assistant proxy; NOT a real human rating]",
            }
        )
    report = compute_calibration(
        judge_scores,
        proxy_ratings,
        {"p1-judge-rubric-v1"},
        ratings_kind="assistant_proxy",
    )
    assert report["status"] == "assistant_proxy_ratings"
    assert report["ratings_kind"] == "assistant_proxy_ai"
    assert report["is_real_human_calibration"] is False
    assert report["overall"]["spearman"] == pytest.approx(1.0)
    assert report["overall"]["passed"] is None
    assert report["overall"]["proxy_above_threshold"] is True
    assert "simulated_above_threshold" not in report["overall"]
    assert report["by_dimension"]["clarity"]["passed"] is None
    assert any("不是真实人工评分" in note for note in report["notes"])


def test_calibrate_cli_rejects_proxy_ids_under_human_kind(
    work_dir: Path,
) -> None:
    judge_csv = work_dir / "ai_judge.csv"
    with judge_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sample_id", "dimension", "score", "rubric_version"]
        )
        writer.writeheader()
        for index in range(1, 4):
            for dimension in DIMENSIONS:
                writer.writerow(
                    {
                        "sample_id": f"judge-{index:03d}",
                        "dimension": dimension,
                        "score": 4,
                        "rubric_version": "p1-judge-rubric-v1",
                    }
                )
    ratings_csv = work_dir / "assistant_proxy_ratings.csv"
    with ratings_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "rater_id", *DIMENSIONS, "note"])
        writer.writeheader()
        for index in range(1, 4):
            writer.writerow(
                {
                    "sample_id": f"judge-{index:03d}",
                    "rater_id": f"{ASSISTANT_PROXY_RATER_PREFIX}1",
                    **{dimension: 4 for dimension in DIMENSIONS},
                    "note": "[AI assistant proxy; NOT a real human rating]",
                }
            )
    out = work_dir / "judge_calibration.json"
    with pytest.raises(SystemExit, match="assistant proxy rater ids"):
        main(
            [
                "--judge-csv",
                str(judge_csv),
                "--ratings",
                str(ratings_csv),
                "--out",
                str(out),
            ]
        )
    assert not out.exists()


def test_calibrate_cli_assistant_proxy_kind_writes_labeled_report(
    work_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    judge_csv = work_dir / "ai_judge.csv"
    with judge_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sample_id", "dimension", "score", "rubric_version"]
        )
        writer.writeheader()
        for index in range(1, 6):
            score = 3 + index % 3
            for dimension in DIMENSIONS:
                writer.writerow(
                    {
                        "sample_id": f"judge-{index:03d}",
                        "dimension": dimension,
                        "score": score,
                        "rubric_version": "p1-judge-rubric-v1",
                    }
                )
    ratings_csv = work_dir / "assistant_proxy_ratings.csv"
    with ratings_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "rater_id", *DIMENSIONS, "note"])
        writer.writeheader()
        for index in range(1, 6):
            score = 3 + index % 3
            writer.writerow(
                {
                    "sample_id": f"judge-{index:03d}",
                    "rater_id": f"{ASSISTANT_PROXY_RATER_PREFIX}1",
                    **{dimension: score for dimension in DIMENSIONS},
                    "note": "[AI assistant proxy; NOT a real human rating]",
                }
            )
    out = work_dir / "judge_calibration_assistant_proxy.json"
    assert (
        main(
            [
                "--judge-csv",
                str(judge_csv),
                "--ratings",
                str(ratings_csv),
                "--ratings-kind",
                "assistant_proxy",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["status"] == "assistant_proxy_ratings"
    assert report["ratings_kind"] == "assistant_proxy_ai"
    assert report["overall"]["passed"] is None
    assert report["overall"]["proxy_above_threshold"] is True
    assert report["is_real_human_calibration"] is False
    assert report["n_samples"] == 5
    assert capsys.readouterr().out.startswith("{")