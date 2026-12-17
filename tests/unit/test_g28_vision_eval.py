"""G28 unit proof for the separate vision robustness evaluation snapshot."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from shiheng.ai.fake import FakeVisionClient
from shiheng.evaluation.g26_vision_eval import MANIFEST_PATH
from shiheng.evaluation.g28_vision_eval import (
    EVAL_VERSION,
    REPORT_SCHEMA_VERSION,
    run_g28_evaluation,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def _manifest_with_cases(tmp_path: Path) -> Path:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected = [
        [{"food_id": "apple", "grams": None, "note": ""}],
        [{"food_id": "tomato", "grams": None, "note": ""}],
        [{"food_id": "rice", "grams": None, "note": ""}],
        [{"food_id": "egg", "grams": None, "note": ""}],
    ]
    cases = payload["cases"][:4]
    for index, case in enumerate(cases, start=1):
        filename = f"g28-test-{index}.png"
        (tmp_path / filename).write_bytes(PNG_BYTES)
        case["image_file"] = filename
        case["image_sha256"] = hashlib.sha256(PNG_BYTES).hexdigest()
        case["image_bytes"] = len(PNG_BYTES)
        case["expected_items"] = expected[index - 1]
        case["annotation_note"] = "G28 deterministic test fixture"
    payload["cases"] = cases
    manifest = tmp_path / "g28_test_manifest.json"
    manifest.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return manifest


def test_g28_eval_records_robustness_rescues_and_strict_failures(tmp_path: Path) -> None:
    manifest = _manifest_with_cases(tmp_path)
    fake = FakeVisionClient(
        [
            '{"items":[{"food_id":"apple","grams":150,"confidence":0.9},'
            '{"food_id":"lime","grams":50,"confidence":0.8}]}}',
            '{"items":[{"food_id":"tomato","grams":250,"confidence":0.98}]',
            '{"items":[{"food_id":"avocado","grams":100,"confidence":0.9}]}',
            '{"items":[{"food_id":"egg","grams":0,"confidence":0.0}]}',
        ]
    )
    out_dir = tmp_path / "report"
    summary = run_g28_evaluation(
        manifest_path=manifest,
        images_dir=tmp_path,
        client=fake,
        out_dir=out_dir,
    )
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert summary["case_status"] == {
        "total_cases": 4,
        "ok_cases": 2,
        "api_error_cases": 0,
        "schema_error_cases": 1,
        "unknown_food_cases": 1,
        "api_failure_rate": 0.0,
        "schema_failure_rate": 0.25,
        "unknown_food_rate": 0.25,
        "invalid_output_rate": 0.5,
        "ignored_unknown_food_cases": 1,
        "ignored_unknown_food_ids_total": 1,
    }
    assert summary["food_metrics"]["micro"] == {
        "precision": 1.0,
        "recall": 0.5,
        "f1": 0.6667,
        "tp": 2,
        "fp": 0,
        "fn": 2,
    }
    assert summary["food_metrics"]["exact_set_match_count"] == 2
    assert summary["food_metrics"]["exact_set_match_rate"] == 0.5
    assert summary["quantity_metrics"]["status"] == "not_evaluated"
    assert summary["quantity_metrics"]["mape"] is None
    assert summary["human_correction"]["status"] == "pending"
    assert summary["human_correction"]["human_correction_rate"] is None
    assert summary["invariants"] == {
        "manifest_is_real_photo": True,
        "all_images_hash_verified": True,
        "all_cases_processed": True,
        "single_call_per_image": True,
        "passed": True,
    }
    cases = {case["case_id"]: case for case in summary["cases"]}
    assert cases["G26-001"]["status"] == "ok"
    assert cases["G26-001"]["unknown_food_ids"] == ["lime"]
    assert [
        (item["food_id"], item["grams"]) for item in cases["G26-001"]["predicted_items"]
    ] == [("apple", 150.0)]
    assert cases["G26-002"]["status"] == "ok"
    assert cases["G26-002"]["predicted_items"][0]["food_id"] == "tomato"
    assert cases["G26-003"]["status"] == "unknown_food"
    assert "no known catalog foods" in cases["G26-003"]["error"]
    assert cases["G26-004"]["status"] == "schema_error"
    assert len(fake.calls) == 4

    with (out_dir / "predictions.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 4
    assert rows[0]["unknown_food_ids"] == "lime"
    assert rows[0]["predicted_food_ids"] == "apple"
    assert rows[1]["error"] == ""
    assert rows[2]["status"] == "unknown_food"
    assert rows[3]["status"] == "schema_error"

    manifest_record = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_record["eval_version"] == EVAL_VERSION
    assert manifest_record["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert manifest_record["files"]["summary.json"]["sha256"] == hashlib.sha256(
        (out_dir / "summary.json").read_bytes()
    ).hexdigest()
    assert manifest_record["files"]["predictions.csv"]["sha256"] == hashlib.sha256(
        (out_dir / "predictions.csv").read_bytes()
    ).hexdigest()
    assert all(
        name in manifest_record["inputs"]
        for name in (
            "g28_test_manifest.json",
            "images/g28-test-1.png",
            "images/g28-test-4.png",
        )
    )