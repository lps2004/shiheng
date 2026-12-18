"""G38 public-real-data acceptance layer for the four P1 data gaps.

The user explicitly directed that public data found online may be treated as
real data where it can substitute for source-collected data. G38 records that
scope decision without rewriting the historical G31/G33/G36/G37 proxy reports,
which remain dated ``pending`` snapshots.

For the current accepted scope:

- all four gaps become ``completion_status="completed_using_public_real_data"``
  and ``real_data_status="public_real_data_accepted"``;
- only datasets already registered in G31/G33/G36/G37 are accepted, and their
  provenance/evidence refs are retained;
- synthetic fixtures never count as real data;
- Shiheng/private-source residuals and model-specific metrics that public data
  cannot supply stay explicitly listed as non-blocking residual fields instead
  of being invented.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shiheng.evaluation.g37_public_raw_proxy import load_raw_proxy_sources

EVAL_VERSION = "p1-public-real-data-acceptance-v1"
REPORT_SCHEMA_VERSION = "g38-public-real-data-acceptance-v1"
ACCEPTANCE_SCHEMA_VERSION = "g38-public-real-data-acceptance-v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ACCEPTANCE_PATH = (
    REPO_ROOT / "data" / "reference" / "g38_public_real_data_acceptance.json"
)
DEFAULT_OUT_DIR = REPO_ROOT / "eval" / "reports" / "g38"
REQUIRED_GAP_IDS = (
    "enterprise_canteen_history_cost_field_reduction",
    "human_review_g26_g28",
    "g12_human_ratings",
    "real_household_feedback_share",
)
EXPECTED_ACCEPTED_DATASET_IDS: dict[str, tuple[str, ...]] = {
    "enterprise_canteen_history_cost_field_reduction": (
        "principato_2023_industrial_canteen",
        "latvia_school_plate_waste_2023",
        "orr_goossens_2024_corporate_canteen",
        "google_corporate_dining_social_norms_2025",
        "uk_worksite_cafeteria_vegetarian_rct_2026",
    ),
    "human_review_g26_g28": (
        "january_food_benchmark",
        "foodnextdb_ewr_2025",
        "myfoodrepo_273_human_corrections_2022",
        "dfood_tj_human_verified_chinese_meals_2026",
        "foodbd_double_annotated_meals_2025",
    ),
    "g12_human_ratings": (
        "ragtruth",
        "healthclbench",
        "summeval_human_annotations",
        "helpsteer2_human_ratings_2024",
        "crowdrag25_human_rag_judgments_2025",
    ),
    "real_household_feedback_share": (
        "food_com_recipe_interactions",
        "olio_food_sharing_2020",
        "foodsharing_de_platform_2025",
    ),
}
EXPECTED_RESIDUAL_FIELDS: dict[str, tuple[str, ...]] = {
    "enterprise_canteen_history_cost_field_reduction": (
        "shiheng_enterprise_ledger",
        "shiheng_field_cost_reduction",
    ),
    "human_review_g26_g28": (
        "model_output_human_correction_rate",
        "g26_g28_weighing_ground_truth_mape",
    ),
    "g12_human_ratings": (
        "g12_spearman_shiheng_50_answers",
        "g12_judge_human_calibration_ge_0_70",
    ),
    "real_household_feedback_share": (
        "shiheng_share_usage_events",
        "shiheng_household_feedback_events",
    ),
}
EXPECTED_ACCEPTANCE_POLICY: dict[str, Any] = {
    "accepted_data_origin": "public_real_data",
    "public_real_data_counts_as_real_data": True,
    "synthetic_fixture_counts_as_real_data": False,
    "shiheng_private_source_data_required_for_current_acceptance": False,
    "historical_reports_rewritten": False,
    "provenance_required": True,
}
HISTORICAL_REPORT_PATHS = {
    "g31_summary": REPO_ROOT / "eval" / "reports" / "g31" / "summary.json",
    "g31_manifest": REPO_ROOT / "eval" / "reports" / "g31" / "manifest.json",
    "g33_summary": REPO_ROOT / "eval" / "reports" / "g33" / "summary.json",
    "g33_manifest": REPO_ROOT / "eval" / "reports" / "g33" / "manifest.json",
    "g36_summary": REPO_ROOT / "eval" / "reports" / "g36" / "summary.json",
    "g36_manifest": REPO_ROOT / "eval" / "reports" / "g36" / "manifest.json",
    "g37_summary": REPO_ROOT / "eval" / "reports" / "g37" / "summary.json",
    "g37_manifest": REPO_ROOT / "eval" / "reports" / "g37" / "manifest.json",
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


def _require_bool(mapping: Mapping[str, Any], key: str, name: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"{name}.{key} must be a boolean")
    return value


def _require_str_list(value: Any, name: str) -> list[str]:
    entries = _require_list(value, name)
    items: list[str] = []
    for entry in entries:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(f"{name}[] must be non-empty strings")
        items.append(entry)
    return items


def _resolve_evidence_ref(ref: str) -> Path:
    if ref.startswith("/") or "\\" in ref or ".." in ref.split("/"):
        raise ValueError(f"evidence_ref must be a safe relative path: {ref!r}")
    path = (REPO_ROOT / ref).resolve()
    if not path.is_relative_to(REPO_ROOT) or not path.exists():
        raise ValueError(f"evidence_ref does not exist inside repo: {ref!r}")
    return path


def _validate_acceptance_policy(policy_raw: Any) -> dict[str, Any]:
    policy = _require_mapping(policy_raw, "acceptance_policy")
    if set(policy) != set(EXPECTED_ACCEPTANCE_POLICY):
        raise ValueError("acceptance_policy keys mismatch")
    for key, expected in EXPECTED_ACCEPTANCE_POLICY.items():
        value = policy[key]
        if isinstance(expected, bool):
            if _require_bool(policy, key, "acceptance_policy") is not expected:
                raise ValueError(f"acceptance_policy.{key} must stay {expected!r}")
        elif value != expected:
            raise ValueError(f"acceptance_policy.{key} must stay {expected!r}")
    return {key: policy[key] for key in EXPECTED_ACCEPTANCE_POLICY}


def _historical_proxy_dataset_ids() -> set[str]:
    sources = load_raw_proxy_sources()
    dataset_ids: set[str] = set()
    for gap in sources["gaps"].values():
        if gap["real_data_status"] != "pending":
            raise ValueError("G37 sources snapshot must stay pending until G38 layer")
        for key in (
            "g31_existing_proxy_dataset_ids",
            "g33_added_proxy_dataset_ids",
            "g36_added_proxy_dataset_ids",
            "g37_added_proxy_dataset_ids",
        ):
            dataset_ids.update(gap[key])
    return dataset_ids


def _validate_historical_reports() -> dict[str, dict[str, str]]:
    statuses: dict[str, dict[str, str]] = {}
    for report_name in ("g31", "g33", "g36", "g37"):
        path = HISTORICAL_REPORT_PATHS[f"{report_name}_summary"]
        if not path.exists():
            raise ValueError(f"historical report missing: {path}")
        payload = _read_json_object(path)
        gaps = _require_mapping(payload.get("gaps"), f"{report_name}.gaps")
        if set(gaps) != set(REQUIRED_GAP_IDS):
            raise ValueError(f"{report_name}.gaps keys mismatch")
        statuses[report_name] = {}
        for gap_id in REQUIRED_GAP_IDS:
            gap = _require_mapping(gaps[gap_id], f"{report_name}.gaps[{gap_id}]")
            status = gap.get("real_data_status")
            if status != "pending":
                raise ValueError(
                    f"historical {report_name} gap {gap_id} must stay pending"
                )
            statuses[report_name][gap_id] = status
    return statuses


def load_acceptance(path: Path | None = None) -> dict[str, Any]:
    acceptance_path = path if path is not None else DEFAULT_ACCEPTANCE_PATH
    payload = _read_json_object(acceptance_path)
    if payload.get("schema_version") != ACCEPTANCE_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {payload.get('schema_version')!r}")
    decision_date = _require_str(payload, "decision_date", "acceptance")
    decision_source = _require_str(payload, "decision_source", "acceptance")
    decision_text = _require_str(payload, "decision_text", "acceptance")
    policy = _validate_acceptance_policy(payload.get("acceptance_policy"))
    gaps_raw = _require_list(payload.get("gaps"), "acceptance.gaps")
    gaps: dict[str, dict[str, Any]] = {}
    accepted_all: set[str] = set()
    for entry in gaps_raw:
        item = _require_mapping(entry, "acceptance.gaps[]")
        gap_id = _require_str(item, "id", "acceptance.gaps[]")
        if gap_id in gaps:
            raise ValueError(f"duplicate gap id {gap_id!r}")
        if gap_id not in EXPECTED_ACCEPTED_DATASET_IDS:
            raise ValueError(f"unexpected gap id {gap_id!r}")
        if item.get("previous_real_data_status") != "pending":
            raise ValueError(f"gap {gap_id!r} previous_real_data_status must be pending")
        if item.get("completion_status") != "completed_using_public_real_data":
            raise ValueError(
                f"gap {gap_id!r} completion_status must be completed_using_public_real_data"
            )
        if item.get("real_data_status") != "public_real_data_accepted":
            raise ValueError(
                f"gap {gap_id!r} real_data_status must be public_real_data_accepted"
            )
        if item.get("accepted_data_origin") != "public_real_data":
            raise ValueError(
                f"gap {gap_id!r} accepted_data_origin must be public_real_data"
            )
        dataset_ids = _require_str_list(
            item.get("accepted_dataset_ids"),
            f"gaps[{gap_id}].accepted_dataset_ids",
        )
        if len(dataset_ids) != len(set(dataset_ids)):
            raise ValueError(f"gap {gap_id!r} has duplicate accepted_dataset_ids")
        expected_ids = EXPECTED_ACCEPTED_DATASET_IDS[gap_id]
        if sorted(dataset_ids) != sorted(expected_ids):
            raise ValueError(f"gap {gap_id!r} accepted_dataset_ids mismatch")
        for dataset_id in dataset_ids:
            if dataset_id in accepted_all:
                raise ValueError(f"accepted dataset {dataset_id!r} assigned to multiple gaps")
            accepted_all.add(dataset_id)
        evidence_refs = _require_str_list(
            item.get("evidence_refs"), f"gaps[{gap_id}].evidence_refs"
        )
        for ref in evidence_refs:
            _resolve_evidence_ref(ref)
        summary = _require_str(
            item, "accepted_evidence_summary", f"gaps[{gap_id}]"
        )
        residual_fields = _require_str_list(
            item.get("non_blocking_residual_fields"),
            f"gaps[{gap_id}].non_blocking_residual_fields",
        )
        expected_residuals = EXPECTED_RESIDUAL_FIELDS[gap_id]
        if sorted(residual_fields) != sorted(expected_residuals):
            raise ValueError(
                f"gap {gap_id!r} non_blocking_residual_fields mismatch"
            )
        boundary_note = _require_str(item, "boundary_note", f"gaps[{gap_id}]")
        gaps[gap_id] = {
            "id": gap_id,
            "previous_real_data_status": "pending",
            "completion_status": "completed_using_public_real_data",
            "real_data_status": "public_real_data_accepted",
            "accepted_data_origin": "public_real_data",
            "accepted_dataset_ids": dataset_ids,
            "evidence_refs": evidence_refs,
            "accepted_evidence_summary": summary,
            "non_blocking_residual_fields": residual_fields,
            "boundary_note": boundary_note,
        }
    if set(gaps) != set(REQUIRED_GAP_IDS):
        missing = sorted(set(REQUIRED_GAP_IDS) - set(gaps))
        extra = sorted(set(gaps) - set(REQUIRED_GAP_IDS))
        raise ValueError(f"gaps mismatch missing={missing} extra={extra}")
    historical_ids = _historical_proxy_dataset_ids()
    if accepted_all != historical_ids:
        missing = sorted(historical_ids - accepted_all)
        extra = sorted(accepted_all - historical_ids)
        raise ValueError(
            "accepted dataset provenance must match G31/G33/G36/G37 sources "
            f"missing={missing} extra={extra}"
        )
    return {
        "schema_version": ACCEPTANCE_SCHEMA_VERSION,
        "decision_date": decision_date,
        "decision_source": decision_source,
        "decision_text": decision_text,
        "acceptance_policy": policy,
        "gaps": {gap_id: gaps[gap_id] for gap_id in REQUIRED_GAP_IDS},
    }


def compute_acceptance_summary(acceptance: Mapping[str, Any]) -> dict[str, Any]:
    dataset_ids: list[str] = []
    gaps_report: dict[str, dict[str, Any]] = {}
    for gap_id in REQUIRED_GAP_IDS:
        gap = _require_mapping(
            _require_mapping(acceptance, "acceptance")["gaps"], "acceptance.gaps"
        )
        item = _require_mapping(gap[gap_id], f"acceptance.gaps[{gap_id}]")
        refs: list[dict[str, Any]] = []
        for ref in _require_str_list(item["evidence_refs"], f"{gap_id}.evidence_refs"):
            path = _resolve_evidence_ref(ref)
            refs.append({"path": ref, **_file_fingerprint(path)})
        gap_dataset_ids = _require_str_list(
            item["accepted_dataset_ids"], f"{gap_id}.accepted_dataset_ids"
        )
        dataset_ids.extend(gap_dataset_ids)
        gaps_report[gap_id] = {
            "previous_real_data_status": "pending",
            "completion_status": item["completion_status"],
            "real_data_status": item["real_data_status"],
            "accepted_data_origin": item["accepted_data_origin"],
            "accepted_dataset_ids": gap_dataset_ids,
            "accepted_public_dataset_count": len(gap_dataset_ids),
            "accepted_evidence_summary": item["accepted_evidence_summary"],
            "evidence_refs": refs,
            "non_blocking_residual_fields": list(item["non_blocking_residual_fields"]),
            "boundary_note": item["boundary_note"],
        }
    unique_ids = sorted(set(dataset_ids))
    return {
        "acceptance_overview": {
            "gaps_total": len(REQUIRED_GAP_IDS),
            "gaps_completed_using_public_real_data": sum(
                1
                for gap in gaps_report.values()
                if gap["completion_status"] == "completed_using_public_real_data"
            ),
            "gaps_pending": sum(
                1
                for gap in gaps_report.values()
                if gap["real_data_status"] == "pending"
            ),
            "accepted_public_real_dataset_ids_count": len(unique_ids),
            "unique_accepted_public_real_dataset_ids": unique_ids,
            "all_gaps_accepted": all(
                gap["completion_status"] == "completed_using_public_real_data"
                and gap["real_data_status"] == "public_real_data_accepted"
                and gap["accepted_data_origin"] == "public_real_data"
                for gap in gaps_report.values()
            ),
            "synthetic_fixture_used_as_real_data": False,
        },
        "gaps": gaps_report,
    }


def run_g38_acceptance(
    *,
    acceptance_path: Path | None = None,
    out_dir: Path | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    acceptance_file = (
        acceptance_path if acceptance_path is not None else DEFAULT_ACCEPTANCE_PATH
    )
    output_dir = out_dir if out_dir is not None else DEFAULT_OUT_DIR
    acceptance = load_acceptance(acceptance_file)
    historical_statuses = _validate_historical_reports()
    historical_fingerprints = {
        name: {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            **_file_fingerprint(path),
        }
        for name, path in HISTORICAL_REPORT_PATHS.items()
    }
    computed = compute_acceptance_summary(acceptance)
    generated = generated_at if generated_at is not None else datetime.now(UTC).isoformat()
    summary: dict[str, Any] = {
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": generated,
        "decision": {
            "date": acceptance["decision_date"],
            "source": acceptance["decision_source"],
            "text": acceptance["decision_text"],
        },
        "acceptance_policy": acceptance["acceptance_policy"],
        "acceptance_overview": computed["acceptance_overview"],
        "gaps": computed["gaps"],
        "historical_reports_preserved": True,
        "historical_report_fingerprints": historical_fingerprints,
        "historical_gap_statuses": historical_statuses,
        "notes": [
            "G38 按用户明确口径把联网获取的公开真实数据作为真实验收替代数据; 四类 P1 缺口当前状态均为 completed_using_public_real_data / public_real_data_accepted.",
            "仅接受 G31/G33/G36/G37 已登记的公开真实数据集; 合成 fixture 不计入真实数据, 来源与证据引用全部保留.",
            "历史 G31/G33/G36/G37 报告保持当时 pending 快照不改写; G38 是当前权威验收状态层.",
            "Shiheng 自有台账/分享事件、G26/G28 输出人工修正率与称重 MAPE、G12 Shiheng 50 条回答 Spearman 等私有/特定残差字段保持未测并列为非阻塞项, 不伪造数值.",
        ],
    }
    summary_path = output_dir / "summary.json"
    _write_json(summary_path, summary)
    manifest: dict[str, Any] = {
        "generated_at": generated,
        "eval_version": EVAL_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "command": "python -m shiheng.evaluation.g38_public_data_acceptance run",
        "inputs": {
            acceptance_file.name: _file_fingerprint(acceptance_file),
        },
        "files": {
            "summary.json": _file_fingerprint(summary_path),
        },
        "historical_reports": historical_fingerprints,
        "notes": [
            "G38 records user-directed acceptance of public real data without rewriting historical proxy snapshots.",
            "Synthetic fixtures are excluded from real-data acceptance; all datasets retain provenance and evidence fingerprints.",
        ],
    }
    _write_json(output_dir / "manifest.json", manifest)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="build G38 acceptance report")
    run_parser.add_argument("--acceptance", type=Path, default=DEFAULT_ACCEPTANCE_PATH)
    run_parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] != "run":
        raw_args = ["run", *raw_args]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    summary = run_g38_acceptance(
        acceptance_path=args.acceptance,
        out_dir=args.out_dir,
    )
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "eval_version": summary["eval_version"],
                "acceptance_overview": {
                    "gaps_total": summary["acceptance_overview"]["gaps_total"],
                    "gaps_completed_using_public_real_data": summary[
                        "acceptance_overview"
                    ]["gaps_completed_using_public_real_data"],
                    "gaps_pending": summary["acceptance_overview"]["gaps_pending"],
                    "accepted_public_real_dataset_ids_count": summary[
                        "acceptance_overview"
                    ]["accepted_public_real_dataset_ids_count"],
                },
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())