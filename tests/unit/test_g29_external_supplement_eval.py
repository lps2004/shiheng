"""G29 unit proof for the independent external weighed and pork_loin supplement."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from shiheng.ai.fake import FakeVisionClient
from shiheng.evaluation.g29_external_supplement_eval import (
    EVAL_VERSION,
    PORK_LOIN_MANIFEST_PATH,
    REPORT_SCHEMA_VERSION,
    WEIGHED_MANIFEST_PATH,
    load_external_registry_summary,
    load_pork_loin_manifest,
    load_weighed_manifest,
    run_g29_evaluation,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def test_g29_manifests_and_registry_are_valid() -> None:
    weighed = load_weighed_manifest()
    assert weighed.schema_version == "g29-weighed-eval-v1"
    assert weighed.ai_generated is False
    assert len(weighed.cases) == 20
    assert len({case.expected_food_id for case in weighed.cases}) == 10
    assert all(case.expected_grams > 0 for case in weighed.cases)
    assert {case.expected_food_id for case in weighed.cases} == {
        "apple",
        "broccoli",
        "carrot",
        "egg",
        "mushroom",
        "potato",
        "rice",
        "yogurt",
        "tomato",
        "sweet_potato",
    }
    pork = load_pork_loin_manifest()
    assert pork.schema_version == "g29-pork-loin-public-images-v1"
    assert len(pork.cases) == 2
    assert {case.expected_food_id for case in pork.cases} == {"pork_loin"}
    assert any("Public domain" in case.license for case in pork.cases)
    assert any("CC BY-SA" in case.license for case in pork.cases)
    registry = load_external_registry_summary()
    assert registry["external_datasets_count"] >= 4
    assert registry["used_dataset_ids"] == ["nutrition5k"]
    assert registry["public_canteen_sources_count"] >= 5
    assert set(registry["unresolved_real_data_ids"]) >= {
        "enterprise_canteen_baseline",
        "human_review_g26_g28",
    }


def _subset_manifests(tmp_path: Path) -> tuple[Path, Path]:
    weighed_payload = json.loads(
        WEIGHED_MANIFEST_PATH.read_text(encoding="utf-8")
    )
    weighed_cases = weighed_payload["cases"][:4]
    for index, case in enumerate(weighed_cases, start=1):
        filename = f"g29-test-w-{index}.png"
        (tmp_path / filename).write_bytes(PNG_BYTES)
        case["image_file"] = filename
        case["image_sha256"] = hashlib.sha256(PNG_BYTES).hexdigest()
        case["image_bytes"] = len(PNG_BYTES)
    weighed_payload["cases"] = weighed_cases
    weighed_manifest = tmp_path / "g29_test_weighed_manifest.json"
    weighed_manifest.write_text(
        json.dumps(weighed_payload, ensure_ascii=False), encoding="utf-8"
    )

    pork_payload = json.loads(
        PORK_LOIN_MANIFEST_PATH.read_text(encoding="utf-8")
    )
    pork_cases = pork_payload["cases"]
    for index, case in enumerate(pork_cases, start=1):
        filename = f"g29-test-p-{index}.jpg"
        (tmp_path / filename).write_bytes(JPEG_BYTES)
        case["image_file"] = filename
        case["image_sha256"] = hashlib.sha256(JPEG_BYTES).hexdigest()
        case["image_bytes"] = len(JPEG_BYTES)
    pork_payload["cases"] = pork_cases
    pork_manifest = tmp_path / "g29_test_pork_manifest.json"
    pork_manifest.write_text(
        json.dumps(pork_payload, ensure_ascii=False), encoding="utf-8"
    )
    return weighed_manifest, pork_manifest


def test_g29_eval_reports_measured_grams_and_separate_pork_supplement(
    tmp_path: Path,
) -> None:
    weighed_manifest, pork_manifest = _subset_manifests(tmp_path)
    fake = FakeVisionClient(
        [
            '{"items":[{"food_id":"apple","grams":150,"confidence":0.9},'
            '{"food_id":"lime","grams":30,"confidence":0.8}]}',
            '{"items":[{"food_id":"apple","grams":120,"confidence":0.9}]}',
            '{"items":[{"food_id":"avocado","grams":60,"confidence":0.9}]}',
            '{"items":[{"food_id":"broccoli","grams":0,"confidence":0.0}]}',
            '{"items":[{"food_id":"pork_loin","grams":300,"confidence":0.9}]}',
            '{"items":[{"food_id":"pork_loin","grams":250,"confidence":0.9}]}',
        ]
    )
    out_dir = tmp_path / "report"
    summary = run_g29_evaluation(
        weighed_manifest_path=weighed_manifest,
        pork_loin_manifest_path=pork_manifest,
        images_dir=tmp_path,
        client=fake,
        out_dir=out_dir,
    )
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert summary["external_registry"]["used_dataset_ids"] == ["nutrition5k"]
    assert summary["weighed_external_dataset"]["cases_count"] == 4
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
    assert summary["food_metrics"]["macro_f1_expected_foods"] == 0.5
    assert summary["food_metrics"]["exact_set_match_count"] == 2
    assert summary["food_metrics"]["exact_set_match_rate"] == 0.5
    ape_one = round(abs(150 - 143) / 143 * 100, 2)
    ape_two = round(abs(120 - 142) / 142 * 100, 2)
    assert summary["quantity_metrics"]["status"] == "evaluated_matched_only"
    assert summary["quantity_metrics"]["labeled_cases"] == 4
    assert summary["quantity_metrics"]["matched_cases"] == 2
    assert summary["quantity_metrics"]["unmatched_cases"] == 2
    assert summary["quantity_metrics"]["coverage_rate"] == 0.5
    assert summary["quantity_metrics"]["mape_percent_matched_only"] == round(
        (ape_one + ape_two) / 2, 2
    )
    assert summary["quantity_metrics"]["mae_grams_matched_only"] == round(
        (7 + 22) / 2, 3
    )
    assert summary["human_correction"]["status"] == "not_claimed"

    cases = {case["case_id"]: case for case in summary["cases"]}
    assert cases["G29-W-001"]["status"] == "ok"
    assert cases["G29-W-001"]["unknown_food_ids"] == ["lime"]
    assert cases["G29-W-001"]["grams_check"]["predicted_grams"] == 150.0
    assert cases["G29-W-001"]["grams_check"]["ape_percent"] == ape_one
    assert cases["G29-W-002"]["grams_check"]["ape_percent"] == ape_two
    assert cases["G29-W-003"]["status"] == "unknown_food"
    assert cases["G29-W-003"]["grams_check"]["predicted_grams"] is None
    assert cases["G29-W-004"]["status"] == "schema_error"
    assert len(fake.calls) == 6

    pork = summary["pork_loin_supplement"]
    assert pork["case_status"]["total_cases"] == 2
    assert pork["case_status"]["ok_cases"] == 2
    assert pork["food_metrics"]["micro"] == {
        "precision": 1.0,
        "recall": 1.0,
        "f1": 1.0,
        "tp": 2,
        "fp": 0,
        "fn": 0,
    }
    assert pork["food_metrics"]["exact_set_match_count"] == 2
    assert pork["quantity_metrics"]["status"] == "not_evaluated"
    assert pork["quantity_metrics"]["mape"] is None
    assert pork["human_correction"]["status"] == "pending"
    assert [case["predicted_items"][0]["food_id"] for case in pork["cases"]] == [
        "pork_loin",
        "pork_loin",
    ]
    assert summary["invariants"] == {
        "weighed_manifest_is_real_measured_data": True,
        "pork_loin_manifest_is_real_photo": True,
        "all_images_hash_verified": True,
        "all_cases_processed": True,
        "single_call_per_image": True,
        "passed": True,
    }

    with (out_dir / "predictions.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 6
    assert rows[0]["subset"] == "nutrition5k_weighed"
    assert rows[0]["unknown_food_ids"] == "lime"
    assert rows[0]["expected_grams"] == "143.0"
    assert rows[0]["predicted_grams"] == "150.0"
    assert rows[2]["status"] == "unknown_food"
    assert rows[3]["status"] == "schema_error"
    assert rows[4]["subset"] == "pork_loin_public"
    assert rows[4]["expected_grams"] == ""
    assert rows[4]["predicted_grams"] == "300.0"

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
            "g29_test_weighed_manifest.json",
            "g29_test_pork_manifest.json",
            "images/g29-test-w-1.png",
            "images/g29-test-p-2.jpg",
        )
    )