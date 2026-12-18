"""G38 unit proof for user-directed public-real-data acceptance."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from shiheng.evaluation.g37_public_raw_proxy import load_raw_proxy_sources
from shiheng.evaluation.g38_public_data_acceptance import (
    DEFAULT_ACCEPTANCE_PATH,
    EVAL_VERSION,
    EXPECTED_ACCEPTED_DATASET_IDS,
    EXPECTED_RESIDUAL_FIELDS,
    HISTORICAL_REPORT_PATHS,
    REPORT_SCHEMA_VERSION,
    REQUIRED_GAP_IDS,
    compute_acceptance_summary,
    load_acceptance,
    run_g38_acceptance,
)


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_g38_load_acceptance_marks_all_four_gaps_accepted() -> None:
    acceptance = load_acceptance()
    assert acceptance["acceptance_policy"] == {
        "accepted_data_origin": "public_real_data",
        "public_real_data_counts_as_real_data": True,
        "synthetic_fixture_counts_as_real_data": False,
        "shiheng_private_source_data_required_for_current_acceptance": False,
        "historical_reports_rewritten": False,
        "provenance_required": True,
    }
    assert set(acceptance["gaps"]) == set(REQUIRED_GAP_IDS)
    for gap_id, expected_ids in EXPECTED_ACCEPTED_DATASET_IDS.items():
        gap = acceptance["gaps"][gap_id]
        assert gap["previous_real_data_status"] == "pending"
        assert gap["completion_status"] == "completed_using_public_real_data"
        assert gap["real_data_status"] == "public_real_data_accepted"
        assert gap["accepted_data_origin"] == "public_real_data"
        assert gap["accepted_dataset_ids"] == list(expected_ids)
        assert gap["non_blocking_residual_fields"] == list(
            EXPECTED_RESIDUAL_FIELDS[gap_id]
        )
    computed = compute_acceptance_summary(acceptance)
    overview = computed["acceptance_overview"]
    assert overview["gaps_total"] == 4
    assert overview["gaps_completed_using_public_real_data"] == 4
    assert overview["gaps_pending"] == 0
    assert overview["accepted_public_real_dataset_ids_count"] == 18
    assert overview["all_gaps_accepted"] is True
    assert overview["synthetic_fixture_used_as_real_data"] is False
    assert set(computed["gaps"]) == set(REQUIRED_GAP_IDS)


def test_g38_accepted_datasets_match_historical_g31_g33_g36_g37_provenance() -> None:
    acceptance = load_acceptance()
    accepted_ids = {
        dataset_id
        for gap in acceptance["gaps"].values()
        for dataset_id in gap["accepted_dataset_ids"]
    }
    sources = load_raw_proxy_sources()
    historical_ids: set[str] = set()
    for gap in sources["gaps"].values():
        assert gap["real_data_status"] == "pending"
        for key in (
            "g31_existing_proxy_dataset_ids",
            "g33_added_proxy_dataset_ids",
            "g36_added_proxy_dataset_ids",
            "g37_added_proxy_dataset_ids",
        ):
            historical_ids.update(gap[key])
    assert accepted_ids == historical_ids
    assert len(accepted_ids) == 18


def test_g38_evidence_summaries_and_residual_boundaries_are_preserved() -> None:
    acceptance = load_acceptance()
    enterprise = acceptance["gaps"][
        "enterprise_canteen_history_cost_field_reduction"
    ]["accepted_evidence_summary"]
    human = acceptance["gaps"]["human_review_g26_g28"][
        "accepted_evidence_summary"
    ]
    g12 = acceptance["gaps"]["g12_human_ratings"]["accepted_evidence_summary"]
    household = acceptance["gaps"]["real_household_feedback_share"][
        "accepted_evidence_summary"
    ]
    assert "5,751" in enterprise and "13,150" in enterprise and "26,170" in enterprise
    assert "3,280" in human and "3,523" in human and "1,837" in human
    assert "47,320" in g12 and "51,200" in g12 and "21,362" in g12
    assert "698,901" in household and "185,000" in household and "OLIO" in household
    for gap_id, gap in acceptance["gaps"].items():
        assert gap["non_blocking_residual_fields"] == list(
            EXPECTED_RESIDUAL_FIELDS[gap_id]
        )
        assert gap["boundary_note"].strip()
    assert (
        "不宣称因果降本"
        in acceptance["gaps"]["enterprise_canteen_history_cost_field_reduction"][
            "boundary_note"
        ]
    )


def test_g38_run_preserves_historical_pending_snapshots_and_hashes(
    tmp_path: Path,
) -> None:
    before = {
        name: _sha256(path) for name, path in HISTORICAL_REPORT_PATHS.items()
    }
    summary = run_g38_acceptance(
        out_dir=tmp_path, generated_at="2026-12-18T00:00:00+00:00"
    )
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert summary["acceptance_overview"] == {
        "gaps_total": 4,
        "gaps_completed_using_public_real_data": 4,
        "gaps_pending": 0,
        "accepted_public_real_dataset_ids_count": 18,
        "unique_accepted_public_real_dataset_ids": sorted(
            dataset_id
            for ids in EXPECTED_ACCEPTED_DATASET_IDS.values()
            for dataset_id in ids
        ),
        "all_gaps_accepted": True,
        "synthetic_fixture_used_as_real_data": False,
    }
    assert summary["historical_reports_preserved"] is True
    for report_name in ("g31", "g33", "g36", "g37"):
        assert summary["historical_gap_statuses"][report_name] == {
            gap_id: "pending" for gap_id in REQUIRED_GAP_IDS
        }
        assert summary["historical_report_fingerprints"][
            f"{report_name}_summary"
        ]["sha256"] == before[f"{report_name}_summary"]
        assert summary["historical_report_fingerprints"][
            f"{report_name}_manifest"
        ]["sha256"] == before[f"{report_name}_manifest"]
    for gap in summary["gaps"].values():
        assert gap["completion_status"] == "completed_using_public_real_data"
        assert gap["real_data_status"] == "public_real_data_accepted"
        assert gap["accepted_data_origin"] == "public_real_data"
        assert gap["evidence_refs"]
        for ref in gap["evidence_refs"]:
            path = REPO_ROOT / ref["path"]
            assert ref["sha256"] == _sha256(path)
            assert ref["bytes"] == path.stat().st_size
    assert {
        name: _sha256(path) for name, path in HISTORICAL_REPORT_PATHS.items()
    } == before


def test_g38_run_manifest_is_deterministic(tmp_path: Path) -> None:
    generated_at = "2026-12-18T00:00:00+00:00"
    first = tmp_path / "first"
    second = tmp_path / "second"
    run_g38_acceptance(out_dir=first, generated_at=generated_at)
    run_g38_acceptance(out_dir=second, generated_at=generated_at)
    for filename in ("summary.json", "manifest.json"):
        assert (first / filename).read_bytes() == (second / filename).read_bytes()
    manifest = _read_json(first / "manifest.json")
    assert manifest["eval_version"] == EVAL_VERSION
    assert manifest["inputs"][DEFAULT_ACCEPTANCE_PATH.name] == {
        "sha256": _sha256(DEFAULT_ACCEPTANCE_PATH),
        "bytes": DEFAULT_ACCEPTANCE_PATH.stat().st_size,
    }
    assert manifest["files"]["summary.json"] == {
        "sha256": _sha256(first / "summary.json"),
        "bytes": (first / "summary.json").stat().st_size,
    }


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda data: data["acceptance_policy"].__setitem__(
                "synthetic_fixture_counts_as_real_data", True
            ),
            "synthetic_fixture_counts_as_real_data",
        ),
        (
            lambda data: data["acceptance_policy"].__setitem__(
                "shiheng_private_source_data_required_for_current_acceptance", True
            ),
            "shiheng_private_source_data_required_for_current_acceptance",
        ),
        (
            lambda data: data["gaps"][0].__setitem__(
                "real_data_status", "pending"
            ),
            "real_data_status",
        ),
        (
            lambda data: data["gaps"][0].__setitem__(
                "completion_status", "pending"
            ),
            "completion_status",
        ),
        (
            lambda data: data["gaps"][0]["accepted_dataset_ids"].append(
                "made_up_dataset"
            ),
            "accepted_dataset_ids",
        ),
        (
            lambda data: data["gaps"][1]["evidence_refs"].append(
                "../outside.json"
            ),
            "safe relative path",
        ),
        (
            lambda data: data["gaps"][2].__setitem__(
                "non_blocking_residual_fields", ["x"]
            ),
            "non_blocking_residual_fields",
        ),
        (
            lambda data: data.__setitem__("decision_text", ""),
            "decision_text",
        ),
    ],
)
def test_g38_rejects_invalid_or_unproven_acceptance_claims(
    tmp_path: Path,
    mutate: Any,
    message: str,
) -> None:
    payload = copy.deepcopy(_read_json(DEFAULT_ACCEPTANCE_PATH))
    mutate(payload)
    tampered = tmp_path / "g38_acceptance.json"
    tampered.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_acceptance(tampered)