"""Unit tests for G26 FR-E-11 real-photo vision evaluation."""

from __future__ import annotations

import base64
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from shiheng.ai.fake import FakeVisionClient
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.g26_vision_eval import (
    EVAL_VERSION,
    MANIFEST_PATH,
    SCHEMA_VERSION,
    VisionEvalCase,
    VisionEvalManifest,
    load_case_image,
    load_manifest,
    run_evaluation,
    summarize_human_reviews,
)
from shiheng.shared.errors import AIUnavailableError

_BASE_JPEG = b"\xff\xd8\xff\xe0" + b"shiheng-g26-unit-test"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_manifest(
    tmp_path: Path,
    specs: list[dict[str, Any]],
    *,
    dataset_kind: str = "real_photo_pilot",
    ai_generated: bool = False,
) -> tuple[Path, Path]:
    images_dir = tmp_path / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    cases: list[dict[str, Any]] = []
    for index, spec in enumerate(specs, start=1):
        image_file = f"g26-test-{index:03d}.jpg"
        data = spec.get("image_bytes", _BASE_JPEG + f"-{index}".encode())
        (images_dir / image_file).write_bytes(data)
        cases.append(
            {
                "id": f"G26-{index:03d}",
                "image_file": image_file,
                "download_url": f"https://example.invalid/photos/{index}.jpg",
                "page_url": f"https://example.invalid/photo/{index}",
                "author": "unit-test",
                "license": "Pexels License (page shows Free)",
                "accessed_date": "2026-12-17",
                "scene": "unit_test",
                "image_sha256": spec.get("sha256", _sha256(data)),
                "image_bytes": spec.get("size", len(data)),
                "expected_items": [
                    {"food_id": food_id, "grams": grams, "note": ""}
                    for food_id, grams in spec["expected"]
                ],
                "annotation_note": "unit test synthetic fixture for evaluator logic only",
            }
        )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "dataset_kind": dataset_kind,
        "asset_origin": "public_real_photo",
        "ai_generated": ai_generated,
        "accessed_date": "2026-12-17",
        "scope_note": "unit test manifest",
        "license_note": "unit test license note",
        "cases": cases,
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest_path, images_dir


def _five_case_manifest(tmp_path: Path) -> tuple[Path, Path]:
    return _make_manifest(
        tmp_path,
        [
            {"expected": [("rice", 200), ("egg", 100)]},
            {"expected": [("tomato", 150)]},
            {"expected": [("carrot", 100)]},
            {"expected": [("apple", 100)]},
            {"expected": [("milk", 200)]},
        ],
    )


def _scripted_texts() -> list[str]:
    return [
        json.dumps(
            {
                "items": [
                    {"food_id": "rice", "grams": 300, "confidence": 0.9},
                    {"food_id": "egg", "grams": 100, "confidence": 0.6},
                ]
            }
        ),
        json.dumps(
            {
                "items": [
                    {"food_id": "broccoli", "grams": 100, "confidence": 0.8},
                ]
            }
        ),
        "not json at all",
        json.dumps(
            {
                "items": [
                    {"food_id": "dragonfruit", "grams": 50, "confidence": 0.9},
                ]
            }
        ),
    ]


class _ApiFailFake(FakeVisionClient):
    def analyze(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        system: str,
        user: str,
        temperature: float = 0.0,
        max_tokens: int = 800,
    ) -> Any:
        if not self._texts:
            raise AIUnavailableError("simulated vision endpoint timeout")
        return super().analyze(
            image_bytes=image_bytes,
            mime_type=mime_type,
            system=system,
            user=user,
            temperature=temperature,
            max_tokens=max_tokens,
        )


def test_real_manifest_contract_and_known_catalog_foods() -> None:
    manifest = load_manifest()
    catalog = Catalog.from_dir(default_fixture_dir())
    assert manifest.schema_version == SCHEMA_VERSION
    assert manifest.dataset_kind == "real_photo_pilot"
    assert manifest.asset_origin == "public_real_photo"
    assert manifest.ai_generated is False
    assert manifest.accessed_date == "2026-12-17"
    assert len(manifest.cases) == 100
    assert len({case.id for case in manifest.cases}) == 100
    assert len({case.image_file for case in manifest.cases}) == 100
    assert len({case.image_sha256 for case in manifest.cases}) == 100
    for case in manifest.cases:
        assert case.page_url.startswith("https://www.pexels.com/photo/")
        assert case.download_url.startswith("https://images.pexels.com/photos/")
        assert "Pexels License" in case.license or "CC0" in case.license
        assert case.author
        assert case.accessed_date == manifest.accessed_date
        assert len(case.image_sha256) == 64
        assert 0 < case.image_bytes <= 5 * 1024 * 1024
        assert case.expected_items
        for item in case.expected_items:
            assert item.food_id in catalog.foods
            assert item.grams is None
    covered_foods = {
        item.food_id for case in manifest.cases for item in case.expected_items
    }
    assert len(covered_foods) == 24
    assert "pork_loin" not in covered_foods
    # Explicitly ensure no AI-generated hero image from the earlier smoke test
    # leaked into the real-photo manifest.
    assert all("generated" not in case.image_file.lower() for case in manifest.cases)


def test_real_manifest_rejects_ai_generated_and_unknown_schema(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        VisionEvalManifest.model_validate(
            {
                "schema_version": SCHEMA_VERSION,
                "dataset_kind": "real_photo_pilot",
                "asset_origin": "public_real_photo",
                "ai_generated": True,
                "accessed_date": "2026-12-17",
                "scope_note": "bad",
                "license_note": "bad",
                "cases": [],
            }
        )
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    payload["schema_version"] = "g26-unknown-v999"
    bad_manifest = tmp_path / "bad_schema.json"
    bad_manifest.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported schema_version"):
        load_manifest(bad_manifest)


def test_evaluation_metrics_failures_and_quantity_mape(tmp_path: Path) -> None:
    manifest_path, images_dir = _five_case_manifest(tmp_path)
    client = _ApiFailFake(_scripted_texts())
    summary = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=client,
    )
    assert summary["eval_version"] == EVAL_VERSION
    assert summary["model"]["provider"] == "fake"
    assert summary["model"]["model"] == "fixture-vision-v1"
    assert summary["dataset"]["cases_count"] == 5
    assert summary["dataset"]["ai_generated"] is False
    assert summary["case_status"] == {
        "total_cases": 5,
        "ok_cases": 2,
        "api_error_cases": 1,
        "schema_error_cases": 1,
        "unknown_food_cases": 1,
        "api_failure_rate": 0.2,
        "schema_failure_rate": 0.2,
        "unknown_food_rate": 0.2,
        "invalid_output_rate": 0.4,
    }
    micro = summary["food_metrics"]["micro"]
    assert micro == {
        "precision": 0.6667,
        "recall": 0.3333,
        "f1": 0.4444,
        "tp": 2,
        "fp": 1,
        "fn": 4,
    }
    assert summary["food_metrics"]["macro_f1_expected_foods"] == 0.3333
    assert summary["food_metrics"]["exact_set_match_count"] == 1
    assert summary["food_metrics"]["exact_set_match_rate"] == 0.2
    per_food = {row["food_id"]: row for row in summary["food_metrics"]["per_food"]}
    assert per_food["rice"] == {
        "food_id": "rice",
        "expected_count": 1,
        "predicted_count": 1,
        "tp": 1,
        "fp": 0,
        "fn": 0,
        "precision": 1.0,
        "recall": 1.0,
        "f1": 1.0,
    }
    assert per_food["broccoli"]["fp"] == 1
    assert per_food["broccoli"]["f1"] == 0.0
    assert per_food["milk"]["fn"] == 1

    quantity = summary["quantity_metrics"]
    assert quantity["status"] == "evaluated"
    assert quantity["labeled_items"] == 6
    assert quantity["matched_items"] == 2
    assert quantity["missing_prediction_items"] == 4
    assert quantity["mape"] == 0.25
    assert quantity["mape_percent"] == 25.0

    confidence = summary["confidence_metrics"]
    assert confidence == {
        "threshold": 0.75,
        "predicted_items": 3,
        "low_confidence_items": 1,
        "low_confidence_rate": 0.3333,
    }
    assert summary["latency_ms"] == {
        "count": 4,
        "mean": 1.0,
        "median": 1.0,
        "p95": 1,
        "max": 1,
    }
    assert summary["human_correction"]["status"] == "pending"
    assert summary["human_correction"]["human_correction_rate"] is None

    cases = {case["case_id"]: case for case in summary["cases"]}
    assert cases["G26-001"]["tp"] == ["egg", "rice"]
    assert cases["G26-001"]["exact_set_match"] is True
    assert cases["G26-001"]["grams_checks"][0]["ape_percent"] == 50.0
    assert cases["G26-002"]["fp"] == ["broccoli"]
    assert cases["G26-002"]["fn"] == ["tomato"]
    assert cases["G26-003"]["status"] == "schema_error"
    assert cases["G26-004"]["status"] == "unknown_food"
    assert cases["G26-005"]["status"] == "api_error"
    assert cases["G26-005"]["latency_ms"] is None
    assert len(client.calls) == 4
    assert all("rice" in call[3] for call in client.calls)


def test_quantity_mape_is_not_fabricated_without_grams_ground_truth(
    tmp_path: Path,
) -> None:
    manifest_path, images_dir = _make_manifest(
        tmp_path,
        [{"expected": [("rice", None)]}],
    )
    client = FakeVisionClient(
        [
            json.dumps(
                {"items": [{"food_id": "rice", "grams": 500, "confidence": 0.9}]}
            )
        ]
    )
    summary = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=client,
    )
    assert summary["food_metrics"]["micro"]["f1"] == 1.0
    assert summary["quantity_metrics"] == {
        "status": "not_evaluated",
        "labeled_items": 0,
        "matched_items": 0,
        "missing_prediction_items": 0,
        "mape": None,
        "mape_percent": None,
        "note": "manifest has no verified grams ground truth; MAPE is not fabricated",
    }


def test_duplicate_food_ids_are_aggregated_like_production(tmp_path: Path) -> None:
    manifest_path, images_dir = _make_manifest(
        tmp_path,
        [{"expected": [("rice", None)]}],
    )
    client = FakeVisionClient(
        [
            json.dumps(
                {
                    "items": [
                        {"food_id": "rice", "grams": 100, "confidence": 0.9},
                        {"food_id": "rice", "grams": 50, "confidence": 0.5},
                    ]
                }
            )
        ]
    )
    summary = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=client,
        confidence_threshold=0.75,
    )
    predicted = summary["cases"][0]["predicted_items"]
    assert predicted == [
        {
            "food_id": "rice",
            "grams": 150.0,
            "confidence": 0.5,
            "requires_confirmation": True,
        }
    ]
    assert summary["confidence_metrics"]["low_confidence_items"] == 1


def test_outputs_are_deterministic_manifested_and_do_not_mutate_inputs(
    tmp_path: Path,
) -> None:
    manifest_path, images_dir = _five_case_manifest(tmp_path)
    manifest_before = _sha256(manifest_path.read_bytes())
    image_hashes_before = {
        path.name: _sha256(path.read_bytes())
        for path in sorted(images_dir.iterdir())
    }
    out_dir = tmp_path / "report"
    first = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=_ApiFailFake(_scripted_texts()),
        out_dir=out_dir,
    )
    summary_bytes = (out_dir / "summary.json").read_bytes()
    predictions_text = (out_dir / "predictions.csv").read_text(encoding="utf-8")
    template_text = (out_dir / "human_review_template.csv").read_text(
        encoding="utf-8"
    )
    second = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=_ApiFailFake(_scripted_texts()),
        out_dir=out_dir,
    )
    assert first == second
    assert summary_bytes == (out_dir / "summary.json").read_bytes()
    assert predictions_text == (out_dir / "predictions.csv").read_text(
        encoding="utf-8"
    )
    assert template_text == (out_dir / "human_review_template.csv").read_text(
        encoding="utf-8"
    )
    assert _sha256(manifest_path.read_bytes()) == manifest_before
    assert {
        path.name: _sha256(path.read_bytes())
        for path in sorted(images_dir.iterdir())
    } == image_hashes_before

    with (out_dir / "predictions.csv").open(encoding="utf-8", newline="") as handle:
        prediction_rows = list(csv.DictReader(handle))
    assert len(prediction_rows) == 5
    assert prediction_rows[0]["case_id"] == "G26-001"
    assert prediction_rows[0]["status"] == "ok"
    assert prediction_rows[0]["expected_food_ids"] == "rice;egg"
    assert prediction_rows[0]["predicted_food_ids"] == "egg;rice"
    with (out_dir / "human_review_template.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        review_rows = list(csv.DictReader(handle))
    assert len(review_rows) == 5
    assert all(row["review_status"] == "pending" for row in review_rows)
    assert all(row["reviewer"] == "" for row in review_rows)

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["eval_version"] == EVAL_VERSION
    assert manifest["client"] == {
        "provider": "fake",
        "model": "fixture-vision-v1",
        "confidence_threshold": 0.75,
    }
    assert manifest["inputs"][manifest_path.name]["sha256"] == manifest_before
    assert manifest["inputs"]["images/g26-test-001.jpg"]["sha256"] == (
        image_hashes_before["g26-test-001.jpg"]
    )
    for name in ("summary.json", "predictions.csv", "human_review_template.csv"):
        assert manifest["files"][name]["sha256"] == _sha256(
            (out_dir / name).read_bytes()
        )
        assert manifest["files"][name]["bytes"] == (out_dir / name).stat().st_size


def test_image_hash_and_food_validation_fail_closed(tmp_path: Path) -> None:
    manifest_path, images_dir = _make_manifest(
        tmp_path,
        [{"expected": [("rice", None)]}],
    )
    manifest = load_manifest(manifest_path)
    case: VisionEvalCase = manifest.cases[0]
    tampered = images_dir / case.image_file
    original = tampered.read_bytes()
    tampered.write_bytes(original + b"x")
    with pytest.raises(ValueError, match="bytes mismatch"):
        load_case_image(case, images_dir)
    bad_case = case.model_copy(
        update={"image_bytes": len(original) + 1, "image_sha256": "0" * 64}
    )
    with pytest.raises(ValueError, match="sha256 mismatch"):
        load_case_image(bad_case, images_dir)

    bad_food_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    bad_food_payload["cases"][0]["expected_items"][0]["food_id"] = "dragonfruit"
    bad_food_path = tmp_path / "bad_food.json"
    bad_food_path.write_text(
        json.dumps(bad_food_payload, ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="unknown catalog food 'dragonfruit'"):
        run_evaluation(
            manifest_path=bad_food_path,
            images_dir=images_dir,
            client=FakeVisionClient([]),
        )


def test_human_review_rate_requires_completed_reviewer_rows(tmp_path: Path) -> None:
    manifest_path, images_dir = _five_case_manifest(tmp_path)
    out_dir = tmp_path / "report"
    summary = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=_ApiFailFake(_scripted_texts()),
        out_dir=out_dir,
    )
    template_path = out_dir / "human_review_template.csv"
    with template_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    # Pending template alone stays not measured.
    catalog = Catalog.from_dir(default_fixture_dir())
    assert summarize_human_reviews(
        template_path, summary["cases"], catalog=catalog
    )["status"] == "pending"

    # Reviewer fills every row. Case 1 is unchanged; cases 2-5 need correction.
    verified_by_case = {
        "G26-001": [
            {"food_id": "rice", "grams": 300},
            {"food_id": "egg", "grams": 100},
        ],
        "G26-002": [],
        "G26-003": [{"food_id": "carrot", "grams": 100}],
        "G26-004": [{"food_id": "apple", "grams": 100}],
        "G26-005": [{"food_id": "milk", "grams": 200}],
    }
    for row in rows:
        row["reviewer"] = "human-reviewer-1"
        row["review_status"] = "reviewed"
        row["human_verified_items_json"] = json.dumps(
            verified_by_case[row["case_id"]], ensure_ascii=False
        )
    reviewed_path = out_dir / "human_review.csv"
    with reviewed_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    partial_path = out_dir / "human_review_partial.csv"
    with partial_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerow(rows[0])
        for row in rows[1:]:
            pending_row = dict(row)
            pending_row["reviewer"] = ""
            pending_row["review_status"] = "pending"
            pending_row["human_verified_items_json"] = ""
            writer.writerow(pending_row)
    partial = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=_ApiFailFake(_scripted_texts()),
        review_path=partial_path,
    )
    assert partial["human_correction"]["status"] == "partial"
    assert partial["human_correction"]["reviewed_cases"] == 1
    assert partial["human_correction"]["corrected_cases"] == 0
    assert partial["human_correction"]["human_correction_rate"] == 0.0

    reviewed = run_evaluation(
        manifest_path=manifest_path,
        images_dir=images_dir,
        client=_ApiFailFake(_scripted_texts()),
        review_path=reviewed_path,
    )
    human = reviewed["human_correction"]
    assert human["status"] == "evaluated"
    assert human["reviewed_cases"] == 5
    assert human["pending_cases"] == 0
    assert human["corrected_cases"] == 4
    assert human["human_correction_rate"] == 0.8
    assert human["item_added"] == 3
    assert human["item_removed"] == 1
    assert human["item_grams_changed"] == 0

    # A reviewed row without a reviewer is rejected rather than counted silently.
    rows[0]["reviewer"] = ""
    bad_review_path = out_dir / "human_review_bad.csv"
    with bad_review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="reviewer is required"):
        summarize_human_reviews(
            bad_review_path, summary["cases"], catalog=catalog
        )


def test_base64_guard_accepts_tiny_jpeg_fixture(tmp_path: Path) -> None:
    # Guard against accidentally using PNG magic bytes in unit fixtures.
    manifest_path, images_dir = _make_manifest(
        tmp_path,
        [{"expected": [("rice", None)]}],
    )
    case = load_manifest(manifest_path).cases[0]
    data = (images_dir / case.image_file).read_bytes()
    assert base64.b64encode(data).startswith(b"/9j/")
    assert load_case_image(case, images_dir) == (data, "image/jpeg")