"""G33 expanded public-proxy pack for the four remaining P1 real-data gaps.

G31 established temporary public proxies for enterprise canteen baselines,
human per-image review, G12 human ratings, and household feedback/sharing.
G33 searches and adds stronger public proxies without claiming any of them are
real Shiheng enterprise/human/household results:

- Canteen field reduction/cost: raw direct-weighing microdata from a four-school
  Latvian canteen field experiment (Zenodo 18441715, CC BY 4.0, 5,751 lunches,
  served/waste grams) plus the published aggregate from a six-month corporate
  canteen case study (Orr & Goossens, 2024, Sustainability 16(2), 785: 46%
  waste reduction, 343 kg preserved, >15,500 EUR net savings, two canteens
  serving up to 1,800 people/day). Neither is Shiheng's own baseline/field
  experiment.
- Human review for G26/G28: published FoodNExTDB aggregate (CVPR 2025 Workshop,
  9,263 images, seven nutrition experts, 50k+ labels) including its VLM
  Expert-Weighted Recall table. The full dataset is research-only and was not
  downloaded; the table quantifies expected expert-weighted disagreement
  (e.g., best average EWR 70.16%, cooking style EWR 50.00%) but is not a human
  correction rate on Shiheng's model outputs.
- G12 human ratings: SummEval human annotation release (MIT repository;
  GitHub Yale-LILY/SummEval, annotations on GCS): 1,600 summaries (100 news
  articles x 16 models), 8 annotators each (3 experts + 5 crowd workers),
  four dimensions scored 1-5. It supplies real multi-dimension 1-5 human score
  distributions and agreement, but it is summarization, not Shiheng's 50 RAG
  answers; G12 calibration remains awaiting_human_ratings.
- Household feedback/share: published OLIO peer-to-peer food-sharing platform
  aggregate (Makov et al., 2020, Nature Communications, DOI
  10.1038/s41467-020-14899-5): >170,000 food listings, >30,000 active users,
  60% collected, 91 t diverted, GBP 720-750k retail value. It is a sharing
  usage conversion proxy, not private family link-share events.

All four gaps keep ``real_data_status="pending"`` and temporary proxy statuses;
this module never rewrites G12/G26/G28/G31 reports and never invents human
correction rates, G12 Spearman values, enterprise baselines, or link-share
events.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import statistics
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

EVAL_VERSION = "p1-public-proxy-expansion-v1"
REPORT_SCHEMA_VERSION = "g33-public-proxy-expansion-v1"
SOURCES_SCHEMA_VERSION = "g33-public-proxy-sources-v1"
CANTEEN_SCHEMA_VERSION = "g33-canteen-field-proxy-v1"
G12_SCHEMA_VERSION = "g33-g12-human-rating-proxy-v1"
HUMAN_REVIEW_SCHEMA_VERSION = "g33-human-review-proxy-v1"
HOUSEHOLD_SCHEMA_VERSION = "g33-household-sharing-proxy-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCES_PATH = REPO_ROOT / "data" / "reference" / "g33_public_proxy_sources.json"
DEFAULT_CANTEEN_PATH = REPO_ROOT / "data" / "reference" / "g33_canteen_field_proxy.json"
DEFAULT_G12_PATH = REPO_ROOT / "data" / "reference" / "g33_g12_human_rating_proxy.json"
DEFAULT_HUMAN_REVIEW_PATH = REPO_ROOT / "data" / "reference" / "g33_human_review_proxy.json"
DEFAULT_HOUSEHOLD_PATH = REPO_ROOT / "data" / "reference" / "g33_household_sharing_proxy.json"
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g33"
REQUIRED_GAP_IDS = (
    "enterprise_canteen_history_cost_field_reduction",
    "human_review_g26_g28",
    "g12_human_ratings",
    "real_household_feedback_share",
)
DIMENSIONS = ("coherence", "consistency", "fluency", "relevance")
GRADE_GROUPS = ("grades_1_4", "grades_5_7")
UPSTREAM_REPORT_PATHS = {
    "g12_judge_calibration": REPO_ROOT / "eval" / "reports" / "g12" / "judge_calibration.json",
    "g26_summary": REPO_ROOT / "eval" / "reports" / "g26" / "summary.json",
    "g28_summary": REPO_ROOT / "eval" / "reports" / "g28" / "summary.json",
    "g31_summary": REPO_ROOT / "eval" / "reports" / "g31" / "summary.json",
}

CORPORATE_CANTEEN_URL = "https://www.mdpi.com/2071-1050/16/2/785"
FOODNEXTDB_URL = (
    "https://openaccess.thecvf.com/content/CVPR2025W/MTF/html/"
    "Romero-Tapiador_Are_Vision-Language_Models_Ready_for_Dietary_Assessment_"
    "Exploring_the_Next_CVPRW_2025_paper.html"
)
FOODNEXTDB_PDF_URL = (
    "https://openaccess.thecvf.com/content/CVPR2025W/MTF/papers/"
    "Romero-Tapiador_Are_Vision-Language_Models_Ready_for_Dietary_Assessment_"
    "Exploring_the_Next_CVPRW_2025_paper.pdf"
)
SUMMEVAL_ANNOTATION_URL = (
    "https://storage.googleapis.com/sfr-summarization-repo-research/"
    "model_annotations.aligned.jsonl"
)
SUMMEVAL_REPO_URL = "https://github.com/Yale-LILY/SummEval"
OLIO_PAPER_URL = "https://www.nature.com/articles/s41467-020-14899-5"

CORPORATE_CANTEEN_REPORTED: dict[str, Any] = {
    "canteens": 2,
    "people_served_per_day_up_to": 1800,
    "duration_months": 6,
    "actions_count": 7,
    "food_waste_reduction_percent": 46.0,
    "food_waste_preserved_kg_min": 343.0,
    "nutrition_preserved_kcal_min": 450000.0,
    "net_economic_savings_eur_min": 15500.0,
    "co2eq_avoided_tonnes_min": 31.0,
    "pef_savings_mpt": 213.0,
}

FOODNEXTDB_EWR_TABLE: dict[str, dict[str, float | str]] = {
    "ChatGPT": {
        "group": "closed_source",
        "category": 80.67,
        "category_subcategory": 69.87,
        "category_subcategory_cooking_style": 42.41,
        "average": 64.32,
    },
    "Gemini": {
        "group": "closed_source",
        "category": 85.79,
        "category_subcategory": 74.69,
        "category_subcategory_cooking_style": 50.00,
        "average": 70.16,
    },
    "Claude": {
        "group": "closed_source",
        "category": 82.60,
        "category_subcategory": 69.88,
        "category_subcategory_cooking_style": 45.09,
        "average": 65.86,
    },
    "Moondream": {
        "group": "open_source",
        "category": 76.94,
        "category_subcategory": 63.28,
        "category_subcategory_cooking_style": 23.91,
        "average": 54.71,
    },
    "DeepSeek": {
        "group": "open_source",
        "category": 49.39,
        "category_subcategory": 37.42,
        "category_subcategory_cooking_style": 15.30,
        "average": 34.04,
    },
    "LLaVA": {
        "group": "open_source",
        "category": 63.67,
        "category_subcategory": 48.84,
        "category_subcategory_cooking_style": 28.48,
        "average": 47.00,
    },
}
FOODNEXTDB_SINGLE_MULTI: dict[str, Any] = {
    "model": "Gemini",
    "single_product_ewr": 94.52,
    "multi_product_ewr": 82.18,
    "average_ewr": 88.35,
}
FOODNEXTDB_DATASET_SCALE: dict[str, Any] = {
    "images": 9263,
    "nutrition_experts": 7,
    "expert_annotations": "50000+",
    "categories": 10,
    "subcategories": 62,
    "cooking_styles": 9,
    "source_participants": 100,
    "days_per_participant": 14,
}

OLIO_REPORTED: dict[str, Any] = {
    "period": "2017-04/2018-10",
    "months": 19,
    "food_listings_min": 170000,
    "active_users_min": 30000,
    "collection_rate_percent": 60.0,
    "food_diverted_tonnes": 91.0,
    "food_diverted_tonnes_uncertainty": 1.0,
    "retail_value_gbp_min": 720000.0,
    "retail_value_gbp_max": 750000.0,
    "co2eq_avoided_tonnes_min": 87.0,
    "co2eq_avoided_tonnes_max": 156.0,
    "co2eq_scope_note": "87-156 t CO2 eq avoided estimate focused on Greater London",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_fingerprint(path: Path) -> dict[str, Any]:
    return {"sha256": _sha256(path), "bytes": path.stat().st_size}


def _read_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path.name} must be a JSON object")
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _require_list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    return value


def _require_str(mapping: Mapping[str, Any], key: str, name: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}.{key} must be a non-empty string")
    return value


def _require_int(mapping: Mapping[str, Any], key: str, name: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name}.{key} must be an integer")
    return value


def _require_number(mapping: Mapping[str, Any], key: str, name: str) -> float:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}.{key} must be numeric")
    return float(value)


def _normalize_label(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split()).lower()


def load_expansion_sources(path: Path | None = None) -> dict[str, Any]:
    source_path = path if path is not None else DEFAULT_SOURCES_PATH
    payload = _read_json_object(source_path)
    if payload.get("schema_version") != SOURCES_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    datasets_raw = _require_list(payload.get("proxy_datasets"), "proxy_datasets")
    considered_raw = _require_list(payload.get("considered_not_used"), "considered_not_used")
    gaps_raw = _require_list(payload.get("gaps"), "gaps")
    dataset_ids: list[str] = []
    used_ids: list[str] = []
    for entry in datasets_raw:
        item = _require_mapping(entry, "proxy_datasets[]")
        dataset_id = _require_str(item, "id", "proxy_datasets[]")
        if dataset_id in dataset_ids:
            raise ValueError(f"duplicate proxy dataset id {dataset_id!r}")
        dataset_ids.append(dataset_id)
        if item.get("used_by_g33") is True:
            used_ids.append(dataset_id)
    considered_ids: list[str] = []
    for entry in considered_raw:
        item = _require_mapping(entry, "considered_not_used[]")
        considered_id = _require_str(item, "id", "considered_not_used[]")
        if considered_id in considered_ids:
            raise ValueError(f"duplicate considered id {considered_id!r}")
        considered_ids.append(considered_id)
    gaps: dict[str, dict[str, Any]] = {}
    for entry in gaps_raw:
        item = _require_mapping(entry, "gaps[]")
        gap_id = _require_str(item, "id", "gaps[]")
        if gap_id not in REQUIRED_GAP_IDS:
            raise ValueError(f"unexpected gap id {gap_id!r}")
        if gap_id in gaps:
            raise ValueError(f"duplicate gap id {gap_id!r}")
        proxy_status = _require_str(item, "proxy_status", f"gaps[{gap_id}]")
        if not proxy_status.startswith("temporary_proxy_in_use_until_"):
            raise ValueError(
                f"gap {gap_id!r} proxy_status must start with "
                "'temporary_proxy_in_use_until_'"
            )
        if item.get("real_data_status") != "pending":
            raise ValueError(f"gap {gap_id!r} real_data_status must stay 'pending'")
        g31_ids = _require_list(
            item.get("g31_existing_proxy_dataset_ids"),
            f"gaps[{gap_id}].g31_existing_proxy_dataset_ids",
        )
        if not g31_ids or any(not isinstance(value, str) or not value for value in g31_ids):
            raise ValueError(f"gap {gap_id!r} g31_existing_proxy_dataset_ids invalid")
        added_ids = _require_list(
            item.get("g33_added_proxy_dataset_ids"),
            f"gaps[{gap_id}].g33_added_proxy_dataset_ids",
        )
        if not added_ids:
            raise ValueError(f"gap {gap_id!r} g33_added_proxy_dataset_ids missing")
        for proxy_id in added_ids:
            if not isinstance(proxy_id, str) or proxy_id not in used_ids:
                raise ValueError(
                    f"gap {gap_id!r} references unknown/unused dataset {proxy_id!r}"
                )
        gaps[gap_id] = {
            "proxy_status": proxy_status,
            "real_data_status": "pending",
            "g31_existing_proxy_dataset_ids": list(g31_ids),
            "g33_added_proxy_dataset_ids": list(added_ids),
            "note": _require_str(item, "note", f"gaps[{gap_id}]"),
        }
    if set(gaps) != set(REQUIRED_GAP_IDS):
        missing = sorted(set(REQUIRED_GAP_IDS) - set(gaps))
        raise ValueError(f"proxy registry missing gap ids: {missing}")
    return {
        "manifest_path": "data/reference/g33_public_proxy_sources.json",
        "proxy_datasets_count": len(datasets_raw),
        "used_dataset_ids": sorted(used_ids),
        "considered_not_used_ids": sorted(considered_ids),
        "gaps": {gap_id: gaps[gap_id] for gap_id in REQUIRED_GAP_IDS},
        "temporary_proxy_policy": _require_str(payload, "scope_note", "sources"),
    }


def _numeric_cell(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric, got {value!r}")
    return float(value)


def _read_canteen_sheet(rows: Sequence[Sequence[Any]], school_id: str) -> dict[str, Any]:
    header_index: int | None = None
    for index, row in enumerate(rows):
        values = list(row)
        if (
            len(values) >= 4
            and _normalize_label(values[1]) == "grades 1-4"
            and _normalize_label(values[2]) == "grades 5-7"
        ):
            header_index = index
            break
    if header_index is None:
        raise ValueError(f"{school_id} missing Grades 1-4 / Grades 5-7 header row")
    extracted: dict[str, tuple[float, float, float]] = {}
    for row in rows[header_index + 1 :]:
        values = list(row)
        if len(values) < 4:
            values.extend([None] * (4 - len(values)))
        label = _normalize_label(values[0])
        if label.startswith("actual number of students"):
            key = "students"
        elif label.startswith("food served (total, g)"):
            key = "served"
        elif label.startswith("plate waste (total, g)"):
            key = "waste"
        elif label.startswith("plate waste / food served"):
            key = "waste_percent"
        elif label.startswith("plate waste per 1 student"):
            key = "waste_per_student"
        else:
            continue
        extracted[key] = (
            _numeric_cell(values[1], f"{school_id}.{key}.grades_1_4"),
            _numeric_cell(values[2], f"{school_id}.{key}.grades_5_7"),
            _numeric_cell(values[3], f"{school_id}.{key}.total"),
        )
    required = {"students", "served", "waste", "waste_percent", "waste_per_student"}
    if not required.issubset(extracted):
        raise ValueError(f"{school_id} missing summary rows: {sorted(required - set(extracted))}")

    def _block(column: int, label: str) -> dict[str, Any]:
        return {
            "students": round(extracted["students"][column]),
            "food_served_g": round(extracted["served"][column], 2),
            "plate_waste_g": round(extracted["waste"][column], 2),
            "waste_percent": round(extracted["waste_percent"][column], 2),
            "waste_per_student_g": round(extracted["waste_per_student"][column], 2),
            "label": label,
        }

    return {
        "school_id": school_id,
        "groups": {
            "grades_1_4": _block(0, "Grades 1-4"),
            "grades_5_7": _block(1, "Grades 5-7"),
        },
        "total": _block(2, f"{school_id} total"),
    }


def _normalized_canteen_block(
    block: Mapping[str, Any], name: str, validation_notes: list[str]
) -> dict[str, Any]:
    students_raw = _require_number(block, "students", name)
    if students_raw <= 0 or abs(students_raw - round(students_raw)) > 1e-9:
        raise ValueError(f"{name}.students must be a positive integer")
    students = round(students_raw)
    served = _require_number(block, "food_served_g", name)
    waste = _require_number(block, "plate_waste_g", name)
    if served <= 0 or waste < 0 or waste > served:
        raise ValueError(f"{name} served/waste grams out of range")
    computed_percent = waste / served * 100.0
    computed_per_student = waste / students
    if "waste_percent" in block:
        given = _require_number(block, "waste_percent", name)
        if abs(given - computed_percent) > 0.05:
            validation_notes.append(
                f"{name}.waste_percent given {given:.2f} != computed "
                f"{computed_percent:.2f}; computed value used"
            )
    if "waste_per_student_g" in block:
        given_per_student = _require_number(block, "waste_per_student_g", name)
        if abs(given_per_student - computed_per_student) > 0.05:
            validation_notes.append(
                f"{name}.waste_per_student_g given {given_per_student:.2f} != computed "
                f"{computed_per_student:.2f}; computed value used"
            )
    return {
        "students": students,
        "food_served_g": round(served, 2),
        "plate_waste_g": round(waste, 2),
        "waste_percent": round(computed_percent, 2),
        "waste_per_student_g": round(computed_per_student, 2),
    }


def compute_latvia_metrics(schools: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not schools:
        raise ValueError("at least one school row is required")
    normalized_schools: list[dict[str, Any]] = []
    validation_notes: list[str] = []
    for index, school in enumerate(schools):
        school_id = _require_str(school, "school_id", f"schools[{index}]")
        groups_raw = _require_mapping(school.get("groups"), f"schools[{index}].groups")
        total_raw = _require_mapping(school.get("total"), f"schools[{index}].total")
        groups: dict[str, dict[str, Any]] = {}
        for group_key in GRADE_GROUPS:
            group_raw = _require_mapping(
                groups_raw.get(group_key), f"schools[{index}].groups[{group_key}]"
            )
            groups[group_key] = _normalized_canteen_block(
                group_raw, f"{school_id}.{group_key}", validation_notes
            )
        total = _normalized_canteen_block(
            total_raw, f"{school_id}.total", validation_notes
        )
        for metric_key in ("students", "food_served_g", "plate_waste_g"):
            group_sum = sum(float(groups[key][metric_key]) for key in GRADE_GROUPS)
            if abs(group_sum - float(total[metric_key])) > 0.05:
                raise ValueError(
                    f"{school_id}.total.{metric_key} is not the sum of grade groups"
                )
        normalized_schools.append(
            {"school_id": school_id, "groups": groups, "total": total}
        )

    def _aggregate(blocks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        students = sum(int(block["students"]) for block in blocks)
        served = sum(float(block["food_served_g"]) for block in blocks)
        waste = sum(float(block["plate_waste_g"]) for block in blocks)
        if students <= 0 or served <= 0:
            raise ValueError("aggregate students/served must be positive")
        return {
            "students": students,
            "food_served_g": round(served, 2),
            "plate_waste_g": round(waste, 2),
            "food_served_kg": round(served / 1000.0, 3),
            "plate_waste_kg": round(waste / 1000.0, 3),
            "waste_percent": round(waste / served * 100.0, 2),
            "waste_per_student_g": round(waste / students, 2),
        }

    overall = _aggregate([school["total"] for school in normalized_schools])
    by_grade_group = {
        group_key: _aggregate(
            [school["groups"][group_key] for school in normalized_schools]
        )
        for group_key in GRADE_GROUPS
    }
    percents = [school["total"]["waste_percent"] for school in normalized_schools]
    per_students = [
        school["total"]["waste_per_student_g"] for school in normalized_schools
    ]
    return {
        "schools_count": len(normalized_schools),
        "meal_observations": overall["students"],
        "overall": overall,
        "by_grade_group": by_grade_group,
        "schools": normalized_schools,
        "school_ranges": {
            "waste_percent_min": round(min(percents), 2),
            "waste_percent_max": round(max(percents), 2),
            "waste_per_student_g_min": round(min(per_students), 2),
            "waste_per_student_g_max": round(max(per_students), 2),
        },
        "source_validation_status": (
            "ok"
            if not validation_notes
            else "computed_ratios_used_with_discrepancies_logged"
        ),
        "source_validation_notes": validation_notes,
    }


def compute_corporate_canteen_metrics() -> dict[str, Any]:
    preserved_kg = float(CORPORATE_CANTEEN_REPORTED["food_waste_preserved_kg_min"])
    kcal = float(CORPORATE_CANTEEN_REPORTED["nutrition_preserved_kcal_min"])
    savings = float(CORPORATE_CANTEEN_REPORTED["net_economic_savings_eur_min"])
    reduction = float(CORPORATE_CANTEEN_REPORTED["food_waste_reduction_percent"])
    if not (preserved_kg > 0 and kcal > 0 and savings > 0 and 0 < reduction <= 100):
        raise ValueError("corporate canteen reported values out of range")
    return {
        "reported": dict(CORPORATE_CANTEEN_REPORTED),
        "derived": {
            "economic_savings_eur_per_kg_preserved_min": round(
                savings / preserved_kg, 2
            ),
            "kcal_preserved_per_kg_min": round(kcal / preserved_kg, 2),
        },
    }


def prepare_canteen_proxy(
    *,
    workbook_path: Path,
    readme_path: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    openpyxl: Any = importlib.import_module("openpyxl")
    workbook = openpyxl.load_workbook(str(workbook_path), data_only=True, read_only=True)
    sheet_names = list(workbook.sheetnames)
    schools: list[dict[str, Any]] = []
    for school_number in range(1, 5):
        sheet_name = f"School {school_number}"
        if sheet_name not in sheet_names:
            raise ValueError(f"canteen workbook missing sheet {sheet_name!r}")
        rows = list(workbook[sheet_name].values)
        schools.append(_read_canteen_sheet(rows, sheet_name))
    meta_values: dict[str, str] = {}
    if "Meta-data" in sheet_names:
        for row in workbook["Meta-data"].values:
            values = list(row)
            if len(values) < 2:
                values.extend([None] * (2 - len(values)))
            if values[0] is not None and values[1] is not None:
                meta_values[str(values[0])] = str(values[1])
    metadata_text = " ".join(meta_values.values())
    if "18441715" not in metadata_text:
        raise ValueError("canteen workbook metadata missing Zenodo 18441715 DOI")
    if "CC BY 4.0" not in metadata_text:
        raise ValueError("canteen workbook metadata missing CC BY 4.0 license")
    readme_text = readme_path.read_text(encoding="utf-8")
    if "CC BY 4.0" not in readme_text or "direct weighing" not in readme_text.lower():
        raise ValueError("canteen readme missing expected license/method text")
    metrics = compute_latvia_metrics(schools)
    corporate = compute_corporate_canteen_metrics()
    payload: dict[str, Any] = {
        "schema_version": CANTEEN_SCHEMA_VERSION,
        "dataset_kind": (
            "raw_direct_weighing_field_experiment_plus_"
            "corporate_canteen_case_study_aggregate"
        ),
        "proxy_status": "temporary_proxy_in_use_until_enterprise_data",
        "real_data_status": "pending",
        "source_name": (
            "Latvian school canteen plate-waste field data (Zenodo) + "
            "Orr & Goossens 2024 corporate canteen case study"
        ),
        "accessed_date": accessed_date,
        "latvia_field_experiment": {
            "source_name": (
                "Filtered Plate Waste Measurement Data from Latvian Schools "
                "(Rezekne, Grades 1-7), December 2023"
            ),
            "doi": "https://doi.org/10.5281/zenodo.18441715",
            "url": "https://zenodo.org/records/18441715",
            "license": "CC BY 4.0",
            "associated_publication_doi": "https://doi.org/10.3390/foods14010126",
            "evidence_kind": "raw_direct_weighing_field_experiment_microdata",
            "location": "Rezekne, Latvia; four schools; Grades 1-7",
            "measurement_period": "2023-12-11/2023-12-15",
            "method": "direct weighing of served food and individual plate waste (g)",
            "files": {
                "workbook": {
                    "name": workbook_path.name,
                    **_file_fingerprint(workbook_path),
                },
                "readme": {
                    "name": readme_path.name,
                    **_file_fingerprint(readme_path),
                },
            },
            "summary": metrics,
            "usage_boundary": (
                "Latvian school canteen field-experiment microdata with direct weighing; "
                "students Grades 1-7 and pre-served lunch model, not a Chinese enterprise "
                "canteen or Shiheng baseline/field experiment."
            ),
        },
        "corporate_canteen_case_study": {
            "source_name": (
                "Trimming the Plate: A Comprehensive Case Study on Effective Food "
                "Waste Reduction Strategies in Corporate Canteens "
                "(Orr & Goossens, 2024, Sustainability 16(2), 785)"
            ),
            "doi": "https://doi.org/10.3390/su16020785",
            "url": CORPORATE_CANTEEN_URL,
            "license": "CC BY 4.0 (MDPI open access; published abstract values cited)",
            "evidence_kind": "published_corporate_canteen_case_study_aggregate",
            "reported": corporate["reported"],
            "derived": corporate["derived"],
            "usage_boundary": (
                "Two corporate canteens serving up to 1,800 people/day over six months; "
                "published aggregate only, no raw ledger or causal control group; "
                "temporary enterprise-scale cost/waste-reduction proxy only."
            ),
        },
        "scope_note": (
            "G33 adds a raw direct-weighing canteen field dataset and a corporate canteen "
            "case-study aggregate as stronger temporary proxies for canteen baseline/cost "
            "and field reduction; real Shiheng enterprise ledger and local field experiment "
            "remain pending."
        ),
        "usage_boundary": (
            "Not Shiheng enterprise baseline, not a China field experiment, and not the "
            "real enterprise cost ledger; real_data_status remains pending."
        ),
    }
    _write_json(out_path, payload)
    return payload


def _validate_annotation_list(
    raw: Any, expected_length: int, name: str
) -> list[dict[str, int]]:
    entries = _require_list(raw, name)
    if len(entries) != expected_length:
        raise ValueError(f"{name} must contain {expected_length} annotations")
    annotations: list[dict[str, int]] = []
    for index, entry in enumerate(entries):
        mapping = _require_mapping(entry, f"{name}[{index}]")
        scores: dict[str, int] = {}
        for dimension in DIMENSIONS:
            value = mapping.get(dimension)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
                raise ValueError(f"{name}[{index}].{dimension} must be an integer 1..5")
            scores[dimension] = value
        annotations.append(scores)
    return annotations


def _pairwise_agreement(groups: Sequence[Sequence[int]]) -> dict[str, Any]:
    total_pairs = 0
    exact_pairs = 0
    within_one_pairs = 0
    for scores in groups:
        for left in range(len(scores)):
            for right in range(left + 1, len(scores)):
                total_pairs += 1
                difference = abs(scores[left] - scores[right])
                if difference == 0:
                    exact_pairs += 1
                if difference <= 1:
                    within_one_pairs += 1
    if total_pairs == 0:
        raise ValueError("pairwise agreement requires at least two ratings")
    return {
        "pairs": total_pairs,
        "exact_rate_percent": round(exact_pairs / total_pairs * 100.0, 2),
        "within_one_rate_percent": round(within_one_pairs / total_pairs * 100.0, 2),
    }


def _score_distribution(values: Sequence[int]) -> dict[str, int]:
    counts = Counter(values)
    return {str(score): int(counts.get(score, 0)) for score in range(1, 6)}


def compute_summeval_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not rows:
        raise ValueError("SummEval rows must not be empty")
    article_ids: list[str] = []
    model_ids: list[str] = []
    expert_values: dict[str, list[int]] = {dimension: [] for dimension in DIMENSIONS}
    turker_values: dict[str, list[int]] = {dimension: [] for dimension in DIMENSIONS}
    expert_groups: dict[str, list[list[int]]] = {dimension: [] for dimension in DIMENSIONS}
    turker_groups: dict[str, list[list[int]]] = {dimension: [] for dimension in DIMENSIONS}
    for index, row in enumerate(rows):
        mapping = _require_mapping(row, f"rows[{index}]")
        article_ids.append(_require_str(mapping, "id", f"rows[{index}]"))
        model_ids.append(_require_str(mapping, "model_id", f"rows[{index}]"))
        experts = _validate_annotation_list(
            mapping.get("expert_annotations"), 3, f"rows[{index}].expert_annotations"
        )
        turkers = _validate_annotation_list(
            mapping.get("turker_annotations"), 5, f"rows[{index}].turker_annotations"
        )
        for dimension in DIMENSIONS:
            expert_scores = [annotation[dimension] for annotation in experts]
            turker_scores = [annotation[dimension] for annotation in turkers]
            expert_values[dimension].extend(expert_scores)
            turker_values[dimension].extend(turker_scores)
            expert_groups[dimension].append(expert_scores)
            turker_groups[dimension].append(turker_scores)

    dimensions: dict[str, Any] = {}
    all_gaps: list[float] = []
    for dimension in DIMENSIONS:
        expert_mean = statistics.mean(expert_values[dimension])
        turker_mean = statistics.mean(turker_values[dimension])
        group_gaps = [
            abs(statistics.mean(expert) - statistics.mean(turker))
            for expert, turker in zip(
                expert_groups[dimension], turker_groups[dimension], strict=True
            )
        ]
        all_gaps.extend(group_gaps)
        dimensions[dimension] = {
            "expert": {
                "n_ratings": len(expert_values[dimension]),
                "mean": round(expert_mean, 2),
                "distribution": _score_distribution(expert_values[dimension]),
            },
            "turker": {
                "n_ratings": len(turker_values[dimension]),
                "mean": round(turker_mean, 2),
                "distribution": _score_distribution(turker_values[dimension]),
            },
            "crowd_minus_expert_mean": round(turker_mean - expert_mean, 2),
            "mean_abs_example_group_mean_gap": round(statistics.mean(group_gaps), 2),
            "pairwise_agreement": {
                "expert": _pairwise_agreement(expert_groups[dimension]),
                "turker": _pairwise_agreement(turker_groups[dimension]),
            },
        }

    expert_all = [
        value for dimension in DIMENSIONS for value in expert_values[dimension]
    ]
    turker_all = [
        value for dimension in DIMENSIONS for value in turker_values[dimension]
    ]
    expert_all_groups = [
        scores for dimension in DIMENSIONS for scores in expert_groups[dimension]
    ]
    turker_all_groups = [
        scores for dimension in DIMENSIONS for scores in turker_groups[dimension]
    ]
    return {
        "counts": {
            "examples": len(rows),
            "unique_articles": len(set(article_ids)),
            "models": sorted(set(model_ids)),
            "model_count": len(set(model_ids)),
            "annotators_per_example": {"expert": 3, "turker": 5, "total": 8},
            "dimensions": len(DIMENSIONS),
            "dimension_ratings": {
                "expert": len(expert_all),
                "turker": len(turker_all),
                "total": len(expert_all) + len(turker_all),
            },
        },
        "dimensions": dimensions,
        "overall": {
            "expert_n_ratings": len(expert_all),
            "turker_n_ratings": len(turker_all),
            "total_dimension_ratings": len(expert_all) + len(turker_all),
            "expert_mean": round(statistics.mean(expert_all), 2),
            "turker_mean": round(statistics.mean(turker_all), 2),
            "crowd_minus_expert_mean": round(
                statistics.mean(turker_all) - statistics.mean(expert_all), 2
            ),
            "expert_distribution": _score_distribution(expert_all),
            "turker_distribution": _score_distribution(turker_all),
            "mean_abs_example_group_mean_gap": round(statistics.mean(all_gaps), 2),
            "pairwise_agreement": {
                "expert": _pairwise_agreement(expert_all_groups),
                "turker": _pairwise_agreement(turker_all_groups),
            },
        },
    }


def prepare_summeval_proxy(
    *,
    jsonl_path: Path,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    with jsonl_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                decoded = json.loads(line)
                if not isinstance(decoded, dict):
                    raise ValueError("SummEval JSONL rows must be JSON objects")
                rows.append(decoded)
    metrics = compute_summeval_metrics(rows)
    payload: dict[str, Any] = {
        "schema_version": G12_SCHEMA_VERSION,
        "dataset_kind": "human_multi_dimension_1_to_5_summary_rating_proxy",
        "proxy_status": "temporary_proxy_in_use_until_human_ratings",
        "real_data_status": "pending",
        "source_name": "SummEval human annotations (Yale LILY / Salesforce Research)",
        "source_url": SUMMEVAL_ANNOTATION_URL,
        "repo_url": SUMMEVAL_REPO_URL,
        "paper_url": "https://arxiv.org/abs/2007.12626",
        "license": "MIT (repository license; human annotation release from paper)",
        "accessed_date": accessed_date,
        "input_file": {
            "name": jsonl_path.name,
            **_file_fingerprint(jsonl_path),
        },
        "scope_note": (
            "SummEval provides 1,600 human-annotated summaries (100 news articles x 16 "
            "models) with 3 experts + 5 crowd workers per summary, scoring coherence, "
            "consistency, fluency, and relevance on 1-5 scales. It fills the public "
            "multi-dimension 1-5 human-rating distribution/agreement proxy gap for G12."
        ),
        "metrics": metrics,
        "usage_boundary": (
            "Summarization human ratings, not five-dimension 1-5 ratings of Shiheng's 50 "
            "RAG answers; G12 calibration remains awaiting_human_ratings with Spearman/"
            "passed null. Do not treat these proxy statistics as G12 human calibration."
        ),
    }
    _write_json(out_path, payload)
    return payload


def compute_foodnextdb_metrics() -> dict[str, Any]:
    levels = (
        "category",
        "category_subcategory",
        "category_subcategory_cooking_style",
    )
    normalized: dict[str, dict[str, float | str]] = {}
    for model_name, row in FOODNEXTDB_EWR_TABLE.items():
        group = _require_str(row, "group", f"ewr[{model_name}]")
        values = {
            level: _require_number(row, level, f"ewr[{model_name}]") for level in levels
        }
        average = _require_number(row, "average", f"ewr[{model_name}]")
        for level, value in values.items():
            if not 0.0 <= value <= 100.0:
                raise ValueError(f"ewr[{model_name}].{level} out of 0..100")
        expected_average = statistics.mean(values.values())
        if abs(expected_average - average) > 0.02:
            raise ValueError(f"ewr[{model_name}].average inconsistent with levels")
        normalized[model_name] = {
            "group": group,
            **{level: round(value, 2) for level, value in values.items()},
            "average": round(average, 2),
        }
    best_name = max(normalized, key=lambda name: float(normalized[name]["average"]))
    worst_name = min(normalized, key=lambda name: float(normalized[name]["average"]))
    mean_average = statistics.mean(
        float(entry["average"]) for entry in normalized.values()
    )
    best = normalized[best_name]
    gap_by_level = {
        level: round(100.0 - float(best[level]), 2) for level in levels
    }
    gap_by_level["average"] = round(100.0 - float(best["average"]), 2)
    single = _require_number(FOODNEXTDB_SINGLE_MULTI, "single_product_ewr", "single_multi")
    multi = _require_number(FOODNEXTDB_SINGLE_MULTI, "multi_product_ewr", "single_multi")
    overall = _require_number(FOODNEXTDB_SINGLE_MULTI, "average_ewr", "single_multi")
    for value in (single, multi, overall):
        if not 0.0 <= value <= 100.0:
            raise ValueError("single/multi EWR out of 0..100")
    if abs(statistics.mean([single, multi]) - overall) > 0.02:
        raise ValueError("single/multi EWR average inconsistent with inputs")
    return {
        "models": normalized,
        "best_model_by_average": {
            "model": best_name,
            "average_ewr": round(float(best["average"]), 2),
        },
        "worst_model_by_average": {
            "model": worst_name,
            "average_ewr": round(float(normalized[worst_name]["average"]), 2),
        },
        "mean_average_ewr_all_models": round(mean_average, 2),
        "best_model_ewr_gap_percent": gap_by_level,
        "single_vs_multi_product_best_model": {
            "model": _require_str(FOODNEXTDB_SINGLE_MULTI, "model", "single_multi"),
            "single_product_ewr": round(single, 2),
            "multi_product_ewr": round(multi, 2),
            "average_ewr": round(overall, 2),
            "single_product_gap_percent": round(100.0 - single, 2),
            "multi_product_gap_percent": round(100.0 - multi, 2),
            "average_gap_percent": round(100.0 - overall, 2),
        },
        "human_correction_rate": None,
        "correction_flags_available": False,
    }


def prepare_human_review_proxy(
    *,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    metrics = compute_foodnextdb_metrics()
    payload: dict[str, Any] = {
        "schema_version": HUMAN_REVIEW_SCHEMA_VERSION,
        "dataset_kind": "published_vlm_expert_ewr_benchmark_proxy",
        "proxy_status": "temporary_proxy_in_use_until_human_review",
        "real_data_status": "pending",
        "source_name": (
            "FoodNExTDB: Are Vision-Language Models Ready for Dietary Assessment? "
            "(Romero-Tapiador et al., CVPR 2025 Workshops)"
        ),
        "paper_url": FOODNEXTDB_URL,
        "pdf_url": FOODNEXTDB_PDF_URL,
        "dataset_repo_url": "https://github.com/AI4Food/FoodNExtDB",
        "evidence_kind": "published_benchmark_aggregate_only",
        "license_note": (
            "FoodNExTDB dataset access page states research-only, non-commercial use; "
            "full archive was not downloaded. Only the paper's published dataset scale "
            "and Expert-Weighted Recall (EWR) table are recorded here."
        ),
        "accessed_date": accessed_date,
        "dataset_scale": dict(FOODNEXTDB_DATASET_SCALE),
        "metrics": metrics,
        "usage_boundary": (
            "EWR measures VLM agreement with seven nutrition experts' consensus on 9,263 "
            "expert-labeled food images; 100 - EWR is an expected expert-weighted gap/"
            "review-workload proxy, not a human correction rate on Shiheng outputs. "
            "G26/G28 human_correction_rate remains null/pending."
        ),
    }
    _write_json(out_path, payload)
    return payload


def compute_olio_metrics() -> dict[str, Any]:
    months = _require_number(OLIO_REPORTED, "months", "olio")
    listings = _require_number(OLIO_REPORTED, "food_listings_min", "olio")
    users = _require_number(OLIO_REPORTED, "active_users_min", "olio")
    rate = _require_number(OLIO_REPORTED, "collection_rate_percent", "olio")
    tonnes = _require_number(OLIO_REPORTED, "food_diverted_tonnes", "olio")
    value_low = _require_number(OLIO_REPORTED, "retail_value_gbp_min", "olio")
    value_high = _require_number(OLIO_REPORTED, "retail_value_gbp_max", "olio")
    if not (
        months > 0
        and listings > 0
        and users > 0
        and 0 < rate <= 100
        and tonnes > 0
        and 0 < value_low <= value_high
    ):
        raise ValueError("OLIO reported values out of range")
    kg = tonnes * 1000.0
    return {
        "reported": dict(OLIO_REPORTED),
        "derived": {
            "months": int(months),
            "listings_per_month_min": round(listings / months, 2),
            "listings_per_active_user_min": round(listings / users, 2),
            "estimated_collected_listings_min": round(listings * rate / 100.0),
            "kg_diverted_per_listing_approx": round(kg / listings, 3),
            "retail_value_gbp_per_listing_low": round(value_low / listings, 2),
            "retail_value_gbp_per_listing_high": round(value_high / listings, 2),
            "kg_diverted_per_month_approx": round(kg / months, 2),
        },
        "share_link_events_for_shiheng": None,
        "household_feedback_metric_for_shiheng": None,
    }


def prepare_household_proxy(
    *,
    out_path: Path,
    accessed_date: str = "2026-12-18",
) -> dict[str, Any]:
    metrics = compute_olio_metrics()
    payload: dict[str, Any] = {
        "schema_version": HOUSEHOLD_SCHEMA_VERSION,
        "dataset_kind": "published_peer_to_peer_food_sharing_platform_aggregate",
        "proxy_status": "temporary_proxy_in_use_until_real_household_data",
        "real_data_status": "pending",
        "source_name": (
            "Social and environmental analysis of food waste abatement via the "
            "peer-to-peer sharing economy (Makov et al., 2020, Nature Communications)"
        ),
        "paper_url": OLIO_PAPER_URL,
        "doi": "https://doi.org/10.1038/s41467-020-14899-5",
        "license_note": (
            "Nature Communications open-access article (CC BY 4.0); aggregated values "
            "cited from the article; supplementary spreadsheet not downloaded."
        ),
        "evidence_kind": "published_platform_aggregate_only",
        "accessed_date": accessed_date,
        "metrics": metrics,
        "scope_note": (
            "OLIO peer-to-peer food-sharing platform activity (April 2017-October 2018): "
            ">170,000 edible food listings, >30,000 active users, ~60% collected, 91 +/- 1 t "
            "food diverted. Provides a real sharing-platform conversion proxy for the "
            "household share-usage gap."
        ),
        "usage_boundary": (
            "Peer-to-peer neighbor food-sharing listings/collections, not private family "
            "meal-plan link sharing; no Shiheng link-share events. share_link_events and "
            "household feedback metrics remain null/pending. Food.com G31 feedback proxy "
            "remains active alongside this sharing proxy."
        ),
    }
    _write_json(out_path, payload)
    return payload


def load_canteen_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_CANTEEN_PATH)
    if payload.get("schema_version") != CANTEEN_SCHEMA_VERSION:
        raise ValueError(f"unsupported canteen schema {payload.get('schema_version')!r}")
    if payload.get("real_data_status") != "pending":
        raise ValueError("canteen real_data_status must stay 'pending'")
    if not str(payload.get("proxy_status", "")).startswith(
        "temporary_proxy_in_use_until_"
    ):
        raise ValueError("canteen proxy_status must be temporary")
    latvia = _require_mapping(payload.get("latvia_field_experiment"), "latvia")
    summary = _require_mapping(latvia.get("summary"), "latvia.summary")
    if _require_int(summary, "schools_count", "latvia.summary") != 4:
        raise ValueError("G33 Latvian canteen proxy must contain 4 schools")
    overall = _require_mapping(summary.get("overall"), "latvia.summary.overall")
    if _require_int(overall, "students", "overall") != 5751:
        raise ValueError("unexpected Latvian canteen meal observations")
    corporate = _require_mapping(
        payload.get("corporate_canteen_case_study"), "corporate"
    )
    derived = _require_mapping(corporate.get("derived"), "corporate.derived")
    if _require_number(derived, "economic_savings_eur_per_kg_preserved_min", "derived") <= 0:
        raise ValueError("corporate savings per kg must be positive")
    return payload


def load_g12_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_G12_PATH)
    if payload.get("schema_version") != G12_SCHEMA_VERSION:
        raise ValueError(f"unsupported G12 schema {payload.get('schema_version')!r}")
    if payload.get("real_data_status") != "pending":
        raise ValueError("G12 proxy real_data_status must stay 'pending'")
    if payload.get("proxy_status") != "temporary_proxy_in_use_until_human_ratings":
        raise ValueError("G12 proxy_status must be temporary")
    metrics = _require_mapping(payload.get("metrics"), "g12.metrics")
    counts = _require_mapping(metrics.get("counts"), "g12.metrics.counts")
    if _require_int(counts, "examples", "counts") != 1600:
        raise ValueError("unexpected SummEval example count")
    if _require_int(counts, "unique_articles", "counts") != 100:
        raise ValueError("unexpected SummEval article count")
    if _require_int(counts, "model_count", "counts") != 16:
        raise ValueError("unexpected SummEval model count")
    overall = _require_mapping(metrics.get("overall"), "g12.metrics.overall")
    if _require_int(overall, "total_dimension_ratings", "overall") != 51200:
        raise ValueError("unexpected SummEval dimension rating count")
    return payload


def load_human_review_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_HUMAN_REVIEW_PATH)
    if payload.get("schema_version") != HUMAN_REVIEW_SCHEMA_VERSION:
        raise ValueError(f"unsupported human-review schema {payload.get('schema_version')!r}")
    if payload.get("real_data_status") != "pending":
        raise ValueError("human review real_data_status must stay 'pending'")
    if payload.get("proxy_status") != "temporary_proxy_in_use_until_human_review":
        raise ValueError("human review proxy_status must be temporary")
    metrics = _require_mapping(payload.get("metrics"), "human_review.metrics")
    if metrics.get("human_correction_rate") is not None:
        raise ValueError("human_correction_rate must remain null")
    models = _require_mapping(metrics.get("models"), "human_review.metrics.models")
    if len(models) != 6:
        raise ValueError("FoodNExTDB EWR table must contain 6 models")
    scale = _require_mapping(payload.get("dataset_scale"), "human_review.dataset_scale")
    if _require_int(scale, "images", "dataset_scale") != 9263:
        raise ValueError("unexpected FoodNExTDB image count")
    if _require_int(scale, "nutrition_experts", "dataset_scale") != 7:
        raise ValueError("unexpected FoodNExTDB expert count")
    return payload


def load_household_proxy(path: Path | None = None) -> dict[str, Any]:
    payload = _read_json_object(path if path is not None else DEFAULT_HOUSEHOLD_PATH)
    if payload.get("schema_version") != HOUSEHOLD_SCHEMA_VERSION:
        raise ValueError(f"unsupported household schema {payload.get('schema_version')!r}")
    if payload.get("real_data_status") != "pending":
        raise ValueError("household proxy real_data_status must stay 'pending'")
    if payload.get("proxy_status") != "temporary_proxy_in_use_until_real_household_data":
        raise ValueError("household proxy_status must be temporary")
    metrics = _require_mapping(payload.get("metrics"), "household.metrics")
    if metrics.get("share_link_events_for_shiheng") is not None:
        raise ValueError("share_link_events_for_shiheng must remain null")
    if metrics.get("household_feedback_metric_for_shiheng") is not None:
        raise ValueError("household_feedback_metric_for_shiheng must remain null")
    derived = _require_mapping(metrics.get("derived"), "household.metrics.derived")
    if _require_number(derived, "kg_diverted_per_listing_approx", "derived") <= 0:
        raise ValueError("OLIO kg per listing must be positive")
    return payload


def _upstream_report_fingerprints() -> dict[str, dict[str, Any]]:
    fingerprints: dict[str, dict[str, Any]] = {}
    for name, path in UPSTREAM_REPORT_PATHS.items():
        if not path.exists():
            raise ValueError(f"upstream report missing: {path}")
        fingerprints[name] = {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            **_file_fingerprint(path),
        }
    return fingerprints


def _g12_evidence(metrics: Mapping[str, Any]) -> dict[str, Any]:
    overall = _require_mapping(metrics["overall"], "g12.overall")
    dimensions_raw = _require_mapping(metrics["dimensions"], "g12.dimensions")
    dimensions: dict[str, Any] = {}
    for dimension in DIMENSIONS:
        entry = _require_mapping(dimensions_raw[dimension], f"g12.{dimension}")
        expert = _require_mapping(entry["expert"], f"g12.{dimension}.expert")
        turker = _require_mapping(entry["turker"], f"g12.{dimension}.turker")
        agreement = _require_mapping(
            entry["pairwise_agreement"], f"g12.{dimension}.pairwise_agreement"
        )
        dimensions[dimension] = {
            "expert_mean": _require_number(expert, "mean", f"g12.{dimension}.expert"),
            "turker_mean": _require_number(turker, "mean", f"g12.{dimension}.turker"),
            "crowd_minus_expert_mean": _require_number(
                entry, "crowd_minus_expert_mean", f"g12.{dimension}"
            ),
            "mean_abs_example_group_mean_gap": _require_number(
                entry, "mean_abs_example_group_mean_gap", f"g12.{dimension}"
            ),
            "pairwise_agreement": dict(agreement),
        }
    return {
        "counts": dict(_require_mapping(metrics["counts"], "g12.counts")),
        "overall": {
            "expert_mean": _require_number(overall, "expert_mean", "g12.overall"),
            "turker_mean": _require_number(overall, "turker_mean", "g12.overall"),
            "crowd_minus_expert_mean": _require_number(
                overall, "crowd_minus_expert_mean", "g12.overall"
            ),
            "total_dimension_ratings": _require_int(
                overall, "total_dimension_ratings", "g12.overall"
            ),
            "mean_abs_example_group_mean_gap": _require_number(
                overall, "mean_abs_example_group_mean_gap", "g12.overall"
            ),
            "pairwise_agreement": dict(
                _require_mapping(
                    overall.get("pairwise_agreement"), "g12.overall.pairwise_agreement"
                )
            ),
        },
        "dimensions": dimensions,
        "real_human_calibration": {
            "status": "awaiting_human_ratings",
            "overall_spearman": None,
            "overall_passed": None,
        },
    }


def run_g33_evaluation(
    *,
    sources_path: Path | None = None,
    canteen_path: Path | None = None,
    g12_path: Path | None = None,
    human_review_path: Path | None = None,
    household_path: Path | None = None,
    out_dir: Path | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    source_file = sources_path if sources_path is not None else DEFAULT_SOURCES_PATH
    canteen_file = canteen_path if canteen_path is not None else DEFAULT_CANTEEN_PATH
    g12_file = g12_path if g12_path is not None else DEFAULT_G12_PATH
    human_review_file = (
        human_review_path if human_review_path is not None else DEFAULT_HUMAN_REVIEW_PATH
    )
    household_file = household_path if household_path is not None else DEFAULT_HOUSEHOLD_PATH
    output_dir = out_dir if out_dir is not None else DEFAULT_OUT_DIR

    sources = load_expansion_sources(source_file)
    canteen = load_canteen_proxy(canteen_file)
    g12 = load_g12_proxy(g12_file)
    human_review = load_human_review_proxy(human_review_file)
    household = load_household_proxy(household_file)
    gaps = _require_mapping(sources["gaps"], "sources.gaps")
    expected_statuses = {
        "enterprise_canteen_history_cost_field_reduction": canteen["proxy_status"],
        "human_review_g26_g28": human_review["proxy_status"],
        "g12_human_ratings": g12["proxy_status"],
        "real_household_feedback_share": household["proxy_status"],
    }
    for gap_id, expected_status in expected_statuses.items():
        source_gap = _require_mapping(gaps[gap_id], f"sources.gaps[{gap_id}]")
        if source_gap["proxy_status"] != expected_status:
            raise ValueError(f"{gap_id} proxy_status differs between registry and payload")

    latvia = _require_mapping(canteen["latvia_field_experiment"], "latvia")
    latvia_summary = _require_mapping(latvia["summary"], "latvia.summary")
    corporate = _require_mapping(canteen["corporate_canteen_case_study"], "corporate")
    human_metrics = _require_mapping(human_review["metrics"], "human_review.metrics")
    household_metrics = _require_mapping(household["metrics"], "household.metrics")
    g12_metrics = _require_mapping(g12["metrics"], "g12.metrics")

    gap_reports = {
        "enterprise_canteen_history_cost_field_reduction": {
            "status": canteen["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": canteen["dataset_kind"],
            "source_name": canteen["source_name"],
            "g31_existing_proxy_dataset_ids": list(
                gaps["enterprise_canteen_history_cost_field_reduction"][
                    "g31_existing_proxy_dataset_ids"
                ]
            ),
            "g33_added_proxy_dataset_ids": list(
                gaps["enterprise_canteen_history_cost_field_reduction"][
                    "g33_added_proxy_dataset_ids"
                ]
            ),
            "evidence": {
                "latvia_field_experiment_overall": dict(latvia_summary["overall"]),
                "latvia_by_grade_group": dict(latvia_summary["by_grade_group"]),
                "latvia_school_ranges": dict(latvia_summary["school_ranges"]),
                "latvia_source_validation_status": latvia_summary[
                    "source_validation_status"
                ],
                "latvia_source_validation_notes": list(
                    latvia_summary["source_validation_notes"]
                ),
                "corporate_case_study_reported": dict(corporate["reported"]),
                "corporate_case_study_derived": dict(corporate["derived"]),
            },
            "reference_file": "data/reference/g33_canteen_field_proxy.json",
            "note": gaps["enterprise_canteen_history_cost_field_reduction"]["note"],
        },
        "human_review_g26_g28": {
            "status": human_review["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": human_review["dataset_kind"],
            "source_name": human_review["source_name"],
            "g31_existing_proxy_dataset_ids": list(
                gaps["human_review_g26_g28"]["g31_existing_proxy_dataset_ids"]
            ),
            "g33_added_proxy_dataset_ids": list(
                gaps["human_review_g26_g28"]["g33_added_proxy_dataset_ids"]
            ),
            "evidence": {
                "dataset_scale": dict(human_review["dataset_scale"]),
                "best_model_by_average": dict(
                    human_metrics["best_model_by_average"]
                ),
                "worst_model_by_average": dict(
                    human_metrics["worst_model_by_average"]
                ),
                "mean_average_ewr_all_models": human_metrics[
                    "mean_average_ewr_all_models"
                ],
                "best_model_ewr_gap_percent": dict(
                    human_metrics["best_model_ewr_gap_percent"]
                ),
                "single_vs_multi_product_best_model": dict(
                    human_metrics["single_vs_multi_product_best_model"]
                ),
                "human_correction_rate": None,
                "correction_flags_available": False,
            },
            "reference_file": "data/reference/g33_human_review_proxy.json",
            "note": gaps["human_review_g26_g28"]["note"],
        },
        "g12_human_ratings": {
            "status": g12["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": g12["dataset_kind"],
            "source_name": g12["source_name"],
            "g31_existing_proxy_dataset_ids": list(
                gaps["g12_human_ratings"]["g31_existing_proxy_dataset_ids"]
            ),
            "g33_added_proxy_dataset_ids": list(
                gaps["g12_human_ratings"]["g33_added_proxy_dataset_ids"]
            ),
            "evidence": _g12_evidence(g12_metrics),
            "reference_file": "data/reference/g33_g12_human_rating_proxy.json",
            "note": gaps["g12_human_ratings"]["note"],
        },
        "real_household_feedback_share": {
            "status": household["proxy_status"],
            "real_data_status": "pending",
            "proxy_type": household["dataset_kind"],
            "source_name": household["source_name"],
            "g31_existing_proxy_dataset_ids": list(
                gaps["real_household_feedback_share"][
                    "g31_existing_proxy_dataset_ids"
                ]
            ),
            "g33_added_proxy_dataset_ids": list(
                gaps["real_household_feedback_share"]["g33_added_proxy_dataset_ids"]
            ),
            "evidence": {
                "reported": dict(household_metrics["reported"]),
                "derived": dict(household_metrics["derived"]),
                "share_link_events_for_shiheng": None,
                "household_feedback_metric_for_shiheng": None,
            },
            "reference_file": "data/reference/g33_household_sharing_proxy.json",
            "note": gaps["real_household_feedback_share"]["note"],
        },
    }
    generated = generated_at if generated_at is not None else datetime.now(UTC).isoformat()
    summary: dict[str, Any] = {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": generated,
        "temporary_proxy_policy": {
            "mode": "expand_public_proxies_first_then_real_enterprise_or_human_replacement",
            "real_data_replacement_required": True,
            "claims_boundary": (
                "G33 仅扩充公开临时代理数据, 四类真实数据缺口仍保持 real_data_status="
                "pending; 不改写 G12/G26/G28/G31 原报告, 不把公开代理写成真实验收结果, "
                "不虚构人工修正率/G12 Spearman/企业台账/家庭分享事件。"
            ),
        },
        "public_proxy_sources": sources,
        "gaps": gap_reports,
        "upstream_reports": _upstream_report_fingerprints(),
        "notes": [
            "Independent G33 public-proxy expansion; G12/G26/G28/G31 reports remain unchanged.",
            "All four gaps still require real enterprise, human reviewer/rater, or household data.",
            "Latvian field data and SummEval aggregates are derived locally from public downloads; FoodNExTDB and OLIO use published aggregates only.",
        ],
    }
    summary_path = output_dir / "summary.json"
    _write_json(summary_path, summary)
    manifest: dict[str, Any] = {
        "generated_at": generated,
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": "python -m shiheng.evaluation.g33_public_proxy_expansion run",
        "inputs": {
            source_file.name: _file_fingerprint(source_file),
            canteen_file.name: _file_fingerprint(canteen_file),
            g12_file.name: _file_fingerprint(g12_file),
            human_review_file.name: _file_fingerprint(human_review_file),
            household_file.name: _file_fingerprint(household_file),
        },
        "files": {
            "summary.json": _file_fingerprint(summary_path),
        },
        "upstream_reports": _upstream_report_fingerprints(),
        "notes": [
            "G33 adds stronger temporary public proxies without changing G12/G26/G28/G31 reports.",
            "FoodNExTDB full research-only archive was not downloaded; only published EWR aggregates are recorded.",
            "All real-data statuses remain pending; no human correction rate, G12 Spearman, enterprise ledger, or link-share event is invented.",
        ],
    }
    _write_json(output_dir / "manifest.json", manifest)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="build G33 expanded proxy report")
    run_parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES_PATH)
    run_parser.add_argument("--canteen", type=Path, default=DEFAULT_CANTEEN_PATH)
    run_parser.add_argument("--g12", type=Path, default=DEFAULT_G12_PATH)
    run_parser.add_argument("--human-review", type=Path, default=DEFAULT_HUMAN_REVIEW_PATH)
    run_parser.add_argument("--household", type=Path, default=DEFAULT_HOUSEHOLD_PATH)
    run_parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)

    canteen_parser = subparsers.add_parser(
        "prepare-canteen", help="derive G33 canteen proxy JSON from Latvian Zenodo workbook"
    )
    canteen_parser.add_argument("--xlsx", type=Path, required=True)
    canteen_parser.add_argument("--readme", type=Path, required=True)
    canteen_parser.add_argument("--out", type=Path, default=DEFAULT_CANTEEN_PATH)

    g12_parser = subparsers.add_parser(
        "prepare-g12", help="derive G33 G12 human-rating proxy JSON from SummEval annotations"
    )
    g12_parser.add_argument("--jsonl", type=Path, required=True)
    g12_parser.add_argument("--out", type=Path, default=DEFAULT_G12_PATH)

    human_parser = subparsers.add_parser(
        "prepare-human-review", help="build G33 human-review proxy JSON from published EWR table"
    )
    human_parser.add_argument("--out", type=Path, default=DEFAULT_HUMAN_REVIEW_PATH)

    household_parser = subparsers.add_parser(
        "prepare-household", help="build G33 household-sharing proxy JSON from OLIO aggregates"
    )
    household_parser.add_argument("--out", type=Path, default=DEFAULT_HOUSEHOLD_PATH)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    commands = {
        "run",
        "prepare-canteen",
        "prepare-g12",
        "prepare-human-review",
        "prepare-household",
    }
    if not raw_args or raw_args[0] not in commands:
        raw_args = ["run", *raw_args]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    if args.command == "prepare-canteen":
        payload = prepare_canteen_proxy(
            workbook_path=args.xlsx, readme_path=args.readme, out_path=args.out
        )
        summary = payload["latvia_field_experiment"]["summary"]
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "schools": summary["schools_count"],
                    "meal_observations": summary["meal_observations"],
                    "waste_percent": summary["overall"]["waste_percent"],
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "prepare-g12":
        payload = prepare_summeval_proxy(jsonl_path=args.jsonl, out_path=args.out)
        metrics = payload["metrics"]
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "examples": metrics["counts"]["examples"],
                    "dimension_ratings": metrics["overall"]["total_dimension_ratings"],
                    "expert_mean": metrics["overall"]["expert_mean"],
                    "turker_mean": metrics["overall"]["turker_mean"],
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "prepare-human-review":
        payload = prepare_human_review_proxy(out_path=args.out)
        metrics = payload["metrics"]
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "best_model": metrics["best_model_by_average"],
                    "average_gap_percent": metrics["best_model_ewr_gap_percent"][
                        "average"
                    ],
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "prepare-household":
        payload = prepare_household_proxy(out_path=args.out)
        metrics = payload["metrics"]
        print(
            json.dumps(
                {
                    "out": args.out.as_posix(),
                    "collection_rate_percent": metrics["reported"][
                        "collection_rate_percent"
                    ],
                    "kg_per_listing": metrics["derived"][
                        "kg_diverted_per_listing_approx"
                    ],
                },
                ensure_ascii=False,
            )
        )
        return 0
    summary = run_g33_evaluation(
        sources_path=args.sources,
        canteen_path=args.canteen,
        g12_path=args.g12,
        human_review_path=args.human_review,
        household_path=args.household,
        out_dir=args.out_dir,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "eval_version": summary["eval_version"],
                "real_data_status": {
                    gap_id: gap["real_data_status"]
                    for gap_id, gap in summary["gaps"].items()
                },
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())