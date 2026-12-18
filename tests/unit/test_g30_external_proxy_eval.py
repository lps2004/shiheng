"""G30 unit proof for the independent public external-proxy package."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from shiheng.ai.fake import FakeVisionClient
from shiheng.evaluation.g30_external_proxy_eval import (
    EVAL_VERSION,
    FOOD_WASTE_BASELINE_PATH,
    FPB_MANIFEST_PATH,
    MT_BENCH_PROXY_PATH,
    REPORT_SCHEMA_VERSION,
    FpbManifest,
    compute_mt_bench_agreement,
    load_food_waste_baseline,
    load_fpb_manifest,
    load_mt_bench_proxy,
    load_proxy_sources_summary,
    run_g30_evaluation,
    summarize_food_waste_receipts,
)

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def test_g30_manifests_registry_and_derived_proxies_are_valid() -> None:
    manifest = load_fpb_manifest()
    assert manifest.schema_version == "g30-fpb-weighed-subset-v1"
    assert manifest.ai_generated is False
    assert manifest.license == "CC BY-NC 4.0"
    assert len(manifest.cases) == 9
    assert {case.expected_food_id for case in manifest.cases} == {
        "broccoli",
        "egg",
        "rice",
    }
    assert all(case.expected_grams > 0 for case in manifest.cases)
    assert {case.source_portion for case in manifest.cases} == {
        "small",
        "average",
        "big",
    }
    assert all(
        case.expected_grams
        == {
            "broccoli": {"small": 78.0, "average": 137.0, "big": 208.0},
            "egg": {"small": 45.8, "average": 89.4, "big": 135.2},
            "rice": {"small": 46.6, "average": 95.3, "big": 143.0},
        }[case.expected_food_id][case.source_portion]
        for case in manifest.cases
    )
    assert len({case.image_file for case in manifest.cases}) == 9
    assert len({case.source_image_file for case in manifest.cases}) == 9

    registry = load_proxy_sources_summary()
    assert registry["proxy_datasets_count"] == 3
    assert registry["used_dataset_ids"] == [
        "ai_servicesbb_food_waste",
        "fpb_food_portion_benchmark",
        "mt_bench_human_judgments",
    ]
    assert set(registry["not_substitutable_ids"]) >= {
        "enterprise_canteen_baseline",
        "human_review_g26_g28",
        "g12_human_ratings",
        "real_household_feedback_share",
    }

    mt_bench = load_mt_bench_proxy()
    assert mt_bench["metrics"]["input"]["human_votes"] == 3355
    assert mt_bench["metrics"]["input"]["human_unique_pairs"] == 2396
    assert mt_bench["metrics"]["input"]["gpt4_pairs"] == 2400
    assert mt_bench["metrics"]["input"]["expert_votes"] == 2668
    assert mt_bench["metrics"]["input"]["gpt4_normalized_tie_count"] == 600
    all_majority = mt_bench["metrics"]["all_human_majority_vs_gpt4"]
    assert all_majority == {
        "pairs": 1232,
        "exact_agree": 843,
        "exact_agreement_rate": 0.6843,
        "non_tie_pairs": 757,
        "non_tie_agree": 659,
        "non_tie_agreement_rate": 0.8705,
    }
    expert = mt_bench["metrics"]["expert_human_majority_vs_gpt4"]
    assert expert == {
        "pairs": 1049,
        "exact_agree": 707,
        "exact_agreement_rate": 0.674,
        "non_tie_pairs": 649,
        "non_tie_agree": 557,
        "non_tie_agreement_rate": 0.8582,
    }
    raw = mt_bench["metrics"]["raw_human_votes_vs_gpt4"]
    assert raw["matched_votes"] == 1751
    assert raw["exact_agree"] == 1179
    assert raw["exact_agreement_rate"] == 0.6733
    assert raw["non_tie_votes"] == 1118
    assert raw["non_tie_agree"] == 957
    assert raw["non_tie_agreement_rate"] == 0.856

    food_waste = load_food_waste_baseline()
    summary = food_waste["summary"]
    assert summary["receipt_count"] == 16
    assert summary["photo_count"] == 375
    assert summary["ingredient_row_count"] == 75
    assert summary["mean_served_grams"] == 351.875
    assert summary["mean_returned_grams"] == 103.125
    assert summary["mean_return_rate_percent"] == 29.3
    assert summary["median_return_rate_percent"] == 29.95
    assert summary["min_return_rate_percent"] == 6.18
    assert summary["max_return_rate_percent"] == 54.76
    assert summary["split_breakdown"]["train"]["receipt_count"] == 12
    assert summary["split_breakdown"]["test"]["receipt_count"] == 4
    assert food_waste["verified_known_issues"] == {
        "test_gewicht_nachher_all_zero": True,
        "test_split_receipts": 4,
        "train_split_receipts": 12,
        "after_meal_photos_only": True,
    }


def test_g30_fpb_manifest_rejects_nonpositive_weight() -> None:
    payload = json.loads(FPB_MANIFEST_PATH.read_text(encoding="utf-8"))
    payload["cases"][0]["expected_grams"] = 0
    with pytest.raises(ValidationError, match="expected_grams"):
        FpbManifest.model_validate(payload)


def test_g30_mt_bench_agreement_rules_and_subsets() -> None:
    human = [
        {"question_id": 1, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "expert_1", "winner": "model_a"},
        {"question_id": 1, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "expert_2", "winner": "model_a"},
        {"question_id": 1, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_1", "winner": "model_b"},
        {"question_id": 2, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "expert_3", "winner": "model_b"},
        {"question_id": 2, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_2", "winner": "model_a"},
        {"question_id": 2, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_3", "winner": "tie"},
        {"question_id": 3, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "expert_4", "winner": "model_b"},
        {"question_id": 3, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_4", "winner": "model_b"},
        {"question_id": 4, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_5", "winner": "model_a"},
        {"question_id": 5, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "expert_5", "winner": "tie"},
        {"question_id": 5, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_6", "winner": "tie"},
        {"question_id": 6, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "author_7", "winner": "model_a"},
    ]
    gpt4 = [
        {"question_id": 1, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "gpt4_pair", "winner": "model_a"},
        {"question_id": 2, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "gpt4_pair", "winner": "tie (inconsistent)"},
        {"question_id": 3, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "gpt4_pair", "winner": "model_a"},
        {"question_id": 4, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "gpt4_pair", "winner": "tie"},
        {"question_id": 5, "model_a": "m1", "model_b": "m2", "turn": 1, "judge": "gpt4_pair", "winner": "model_b"},
    ]
    metrics = compute_mt_bench_agreement(human, gpt4)
    assert metrics["input"] == {
        "human_votes": 12,
        "human_unique_pairs": 6,
        "expert_votes": 5,
        "non_expert_votes": 7,
        "gpt4_pairs": 5,
        "human_winner_distribution": {"model_a": 5, "model_b": 4, "tie": 3},
        "gpt4_raw_winner_distribution": {
            "model_a": 2,
            "model_b": 1,
            "tie": 1,
            "tie (inconsistent)": 1,
        },
        "gpt4_normalized_tie_count": 2,
    }
    assert metrics["all_human_majority_vs_gpt4"] == {
        "pairs": 5,
        "exact_agree": 2,
        "exact_agreement_rate": 0.4,
        "non_tie_pairs": 2,
        "non_tie_agree": 1,
        "non_tie_agreement_rate": 0.5,
    }
    assert metrics["expert_human_majority_vs_gpt4"] == {
        "pairs": 4,
        "exact_agree": 1,
        "exact_agreement_rate": 0.25,
        "non_tie_pairs": 2,
        "non_tie_agree": 1,
        "non_tie_agreement_rate": 0.5,
    }
    assert metrics["raw_human_votes_vs_gpt4"] == {
        "matched_votes": 11,
        "exact_agree": 3,
        "exact_agreement_rate": 0.2727,
        "non_tie_votes": 5,
        "non_tie_agree": 2,
        "non_tie_agreement_rate": 0.4,
    }


def test_g30_food_waste_summary_rules() -> None:
    receipts = [
        {
            "bonid": 1,
            "split": "train",
            "photos": 10,
            "ingredient_count": 3,
            "served_grams": 300.0,
            "returned_grams": 60.0,
        },
        {
            "bonid": 2,
            "split": "test",
            "photos": 40,
            "ingredient_count": 2,
            "served_grams": 100.0,
            "returned_grams": 50.0,
        },
    ]
    summary = summarize_food_waste_receipts(receipts)
    assert summary["receipt_count"] == 2
    assert summary["photo_count"] == 50
    assert summary["ingredient_row_count"] == 5
    assert summary["total_served_grams"] == 400.0
    assert summary["total_returned_grams"] == 110.0
    assert summary["weighted_return_rate_percent"] == 27.5
    assert summary["mean_served_grams"] == 200.0
    assert summary["mean_returned_grams"] == 55.0
    assert summary["mean_return_rate_percent"] == 35.0
    assert summary["median_return_rate_percent"] == 35.0
    assert summary["min_return_rate_percent"] == 20.0
    assert summary["max_return_rate_percent"] == 50.0
    assert summary["split_breakdown"]["train"] == {
        "receipt_count": 1,
        "photo_count": 10,
        "mean_served_grams": 300.0,
        "mean_returned_grams": 60.0,
        "mean_return_rate_percent": 20.0,
        "min_return_rate_percent": 20.0,
        "max_return_rate_percent": 20.0,
    }
    assert summary["split_breakdown"]["test"] == {
        "receipt_count": 1,
        "photo_count": 40,
        "mean_served_grams": 100.0,
        "mean_returned_grams": 50.0,
        "mean_return_rate_percent": 50.0,
        "min_return_rate_percent": 50.0,
        "max_return_rate_percent": 50.0,
    }


def _subset_manifest(tmp_path: Path) -> Path:
    payload = json.loads(FPB_MANIFEST_PATH.read_text(encoding="utf-8"))
    selected = [payload["cases"][0], payload["cases"][3], payload["cases"][6], payload["cases"][7]]
    for index, case in enumerate(selected, start=1):
        filename = f"g30-test-f-{index}.jpg"
        (tmp_path / filename).write_bytes(JPEG_BYTES)
        case["image_file"] = filename
        case["image_sha256"] = hashlib.sha256(JPEG_BYTES).hexdigest()
        case["image_bytes"] = len(JPEG_BYTES)
    payload["cases"] = selected
    manifest_path = tmp_path / "g30_test_fpb_manifest.json"
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return manifest_path


def test_g30_eval_reports_fpb_grams_and_proxy_boundaries(tmp_path: Path) -> None:
    manifest_path = _subset_manifest(tmp_path)
    fake = FakeVisionClient(
        [
            '{"items":[{"food_id":"broccoli","grams":80,"confidence":0.9},'
            '{"food_id":"lime","grams":30,"confidence":0.8}]}',
            '{"items":[{"food_id":"egg","grams":50,"confidence":0.9}]}',
            '{"items":[{"food_id":"salmon","grams":100,"confidence":0.9}]}',
            '{"items":[{"food_id":"lime","grams":30,"confidence":0.9}]}',
        ]
    )
    out_dir = tmp_path / "report"
    summary = run_g30_evaluation(
        fpb_manifest_path=manifest_path,
        images_dir=tmp_path,
        client=fake,
        out_dir=out_dir,
    )
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["report_schema_version"] == REPORT_SCHEMA_VERSION
    assert summary["external_proxy_registry"]["used_dataset_ids"] == [
        "ai_servicesbb_food_waste",
        "fpb_food_portion_benchmark",
        "mt_bench_human_judgments",
    ]
    fpb = summary["fpb_weighed_proxy"]
    assert fpb["cases_count"] == 4
    assert fpb["case_status"] == {
        "total_cases": 4,
        "ok_cases": 3,
        "api_error_cases": 0,
        "schema_error_cases": 0,
        "unknown_food_cases": 1,
        "api_failure_rate": 0.0,
        "schema_failure_rate": 0.0,
        "unknown_food_rate": 0.25,
        "invalid_output_rate": 0.25,
        "ignored_unknown_food_cases": 1,
        "ignored_unknown_food_ids_total": 1,
    }
    assert fpb["food_metrics"]["micro"] == {
        "precision": 0.6667,
        "recall": 0.5,
        "f1": 0.5714,
        "tp": 2,
        "fp": 1,
        "fn": 2,
    }
    assert fpb["food_metrics"]["macro_f1_expected_foods"] == 0.6667
    assert fpb["food_metrics"]["exact_set_match_count"] == 2
    assert fpb["food_metrics"]["exact_set_match_rate"] == 0.5
    ape_broccoli = round(abs(80 - 78) / 78 * 100, 2)
    ape_egg = round(abs(50 - 45.8) / 45.8 * 100, 2)
    assert fpb["quantity_metrics"]["status"] == "evaluated_matched_only"
    assert fpb["quantity_metrics"]["labeled_cases"] == 4
    assert fpb["quantity_metrics"]["matched_cases"] == 2
    assert fpb["quantity_metrics"]["unmatched_cases"] == 2
    assert fpb["quantity_metrics"]["coverage_rate"] == 0.5
    assert fpb["quantity_metrics"]["mape_percent_matched_only"] == round(
        (ape_broccoli + ape_egg) / 2, 2
    )
    assert fpb["quantity_metrics"]["mae_grams_matched_only"] == round(
        (2.0 + 4.2) / 2, 3
    )
    assert summary["human_correction"] == {
        "status": "not_claimed",
        "reviewed_cases": 0,
        "total_cases": 4,
        "human_correction_rate": None,
        "note": (
            "G30 使用 FPB 公开称重真值做外部代理评测，未进行人工逐张审核，"
            "不计算人工修正率；G26/G28 的人工审核仍为 pending/null。"
        ),
    }

    cases = {case["case_id"]: case for case in fpb["cases"]}
    assert cases["G30-F-001"]["status"] == "ok"
    assert cases["G30-F-001"]["unknown_food_ids"] == ["lime"]
    assert cases["G30-F-001"]["grams_check"]["predicted_grams"] == 80.0
    assert cases["G30-F-001"]["grams_check"]["ape_percent"] == ape_broccoli
    assert cases["G30-F-004"]["grams_check"]["ape_percent"] == ape_egg
    assert cases["G30-F-007"]["status"] == "ok"
    assert cases["G30-F-007"]["tp"] == []
    assert cases["G30-F-007"]["fp"] == ["salmon"]
    assert cases["G30-F-007"]["fn"] == ["rice"]
    assert cases["G30-F-007"]["grams_check"]["predicted_grams"] is None
    assert cases["G30-F-008"]["status"] == "unknown_food"
    assert cases["G30-F-008"]["fn"] == ["rice"]
    assert len(fake.calls) == 4

    mt_proxy = summary["mt_bench_judge_agreement_proxy"]
    assert mt_proxy["source_name"] == "MT-Bench Human Judgments"
    assert mt_proxy["metrics"]["all_human_majority_vs_gpt4"]["pairs"] == 1232
    assert "不是食衡 RAG" in mt_proxy["usage_boundary"]
    waste_proxy = summary["food_waste_magnitude_proxy"]
    assert waste_proxy["source_name"] == "AI-ServicesBB food-waste-dataset"
    assert waste_proxy["summary"]["mean_return_rate_percent"] == 29.3
    assert "未做视觉模型图片预测" in waste_proxy["usage_boundary"]

    gaps = summary["real_data_gaps"]
    assert gaps["enterprise_canteen_baseline"]["status"] == "not_replaced_by_g30"
    assert gaps["human_review_g26_g28"]["status"] == "pending"
    assert gaps["human_review_g26_g28"]["human_correction_rate"] is None
    assert gaps["g12_human_ratings"]["status"] == "pending"
    assert gaps["real_household_feedback_share"]["status"] == "pending"
    assert gaps["g26_g28_reports"]["status"] == "unchanged"
    assert summary["invariants"] == {
        "fpb_manifest_is_real_measured_data": True,
        "mt_bench_proxy_is_public_human_judgment_data": True,
        "food_waste_baseline_is_public_measured_data": True,
        "all_images_hash_verified": True,
        "all_cases_processed": True,
        "single_call_per_image": True,
        "no_human_review_claimed": True,
        "g26_g28_g29_not_modified": True,
        "passed": True,
    }

    with (out_dir / "predictions.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 4
    assert rows[0]["subset"] == "fpb_train_weighed"
    assert rows[0]["unknown_food_ids"] == "lime"
    assert rows[0]["expected_grams"] == "78.0"
    assert rows[0]["predicted_grams"] == "80.0"
    assert rows[2]["predicted_food_ids"] == "salmon"
    assert rows[3]["status"] == "unknown_food"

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
            "g30_test_fpb_manifest.json",
            "g30_external_proxy_sources.json",
            "g30_mt_bench_proxy.json",
            "g30_food_waste_baseline.json",
            "images/g30-test-f-1.jpg",
            "images/g30-test-f-4.jpg",
        )
    )
    assert MT_BENCH_PROXY_PATH.name == "g30_mt_bench_proxy.json"
    assert FOOD_WASTE_BASELINE_PATH.name == "g30_food_waste_baseline.json"