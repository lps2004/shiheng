from __future__ import annotations

import pytest

from shiheng.evaluation.g12_calibrate import (
    DIMENSIONS,
    bootstrap_ci,
    compute_calibration,
    spearman,
)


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