"""G19 versioned canteen report recalculation evidence on the built-in fixture.

Runs the real FastAPI app + SQLite and inspects API responses, persisted rows
and exported PDFs parsed with pypdf:
1. Baseline generation captures an immutable v1 report and parameter snapshot.
2. Budget recalculation creates a v2 child with the new total budget and delta.
3. Standard recalculation tightens lunch energy and enforces the new window.
4. Capacity recalculation changes lunch labor and updates capacity checks.
5. Dish swap recalculation forces the replacement dish in and the original out.
6. Chained recalculation from v2 creates v3 and inherits v2's effective state.
7. Infeasible recalculation records a conflict report with no fabricated menu.
8. Rejected recalculations leave persisted state unchanged.
9. v2 PDF shows revision/parent/adjustments; baseline PDF has no adjustments.
10. OpenAPI lists the recalculate route and history exposes version lineage.

Synthetic fixture probe only; not real canteen operations or user analytics.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient
from pypdf import PdfReader

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.application.export_contracts import PDF_MEDIA_TYPE
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.infrastructure.orm import CanteenReportRow

EVAL_VERSION = "p1-canteen-recalc-eval-v1"
SCENARIO_FIELDS = ("scenario", "expected", "observed", "passed", "detail")
A4_WIDTH = 595.28
A4_HEIGHT = 841.89


def _row(
    scenario: str,
    expected: str,
    observed: str,
    passed: bool,
    detail: str = "",
) -> dict[str, Any]:
    return {
        "scenario": scenario,
        "expected": expected,
        "observed": observed,
        "passed": passed,
        "detail": detail,
    }


def _wait_task(client: TestClient, task_id: str) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for _ in range(300):
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        payload = cast(dict[str, Any], response.json())
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {payload}")


def _recalculate(
    client: TestClient,
    report_id: str,
    payload: dict[str, Any],
) -> tuple[Any, dict[str, Any], dict[str, Any] | None]:
    response = client.post(
        f"/api/v1/canteen-reports/{report_id}/recalculate",
        json=payload,
    )
    if response.status_code != 202:
        return response, {}, None
    task = _wait_task(client, response.json()["id"])
    report: dict[str, Any] | None = None
    if task.get("status") == "succeeded" and task.get("report_id"):
        report_resp = client.get(f"/api/v1/canteen-reports/{task['report_id']}")
        if report_resp.status_code == 200:
            report = cast(dict[str, Any], report_resp.json())
    return response, task, report


def _pdf_summary(content: bytes) -> tuple[int, int, str, str]:
    reader = PdfReader(io.BytesIO(content))
    pages = len(reader.pages)
    a4 = sum(
        1
        for page in reader.pages
        if round(float(page.mediabox.width), 2) == A4_WIDTH
        and round(float(page.mediabox.height), 2) == A4_HEIGHT
    )
    title = reader.metadata.title if reader.metadata is not None else ""
    text = "".join(
        "".join(page.extract_text() or "" for page in reader.pages).split()
    )
    return pages, a4, title or "", text


def _db_state(db_path: Path) -> tuple[int, str]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT id, payload FROM {CanteenReportRow.__tablename__} ORDER BY id"
        ).fetchall()
    digest = hashlib.sha256(
        "\n".join(f"{row[0]}:{row[1]}" for row in rows).encode("utf-8")
    ).hexdigest()
    return len(rows), digest


def _standard(
    report: dict[str, Any],
    meal_type: str,
    nutrient: str,
) -> dict[str, Any]:
    parameters = cast(dict[str, Any], report["parameters"])
    standards = cast(list[dict[str, Any]], parameters["standards"])
    return next(
        item
        for item in standards
        if item["meal_type"] == meal_type and item["nutrient"] == nutrient
    )


def _capacity(report: dict[str, Any], meal_type: str) -> dict[str, Any]:
    parameters = cast(dict[str, Any], report["parameters"])
    capacities = cast(list[dict[str, Any]], parameters["capacities"])
    return next(item for item in capacities if item["meal_type"] == meal_type)


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g19-eval-"))
    db_path = temp_dir / "eval.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        auto_create_tables=True,
        default_time_limit_s=5.0,
        solver_workers=4,
    )
    rows: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    catalog = load_canteen_catalog()
    facts = catalog.facts()
    try:
        with TestClient(create_app(settings, embedder=HashingEmbeddingClient())) as client:
            created = client.post("/api/v1/canteens/canteen-800/reports")
            assert created.status_code == 202, created.text
            generate_task = _wait_task(client, created.json()["id"])
            assert generate_task.get("status") == "succeeded", generate_task
            base_resp = client.get(
                f"/api/v1/canteen-reports/{generate_task['report_id']}"
            )
            assert base_resp.status_code == 200, base_resp.text
            base = base_resp.json()
            base_id = str(base["id"])
            base_snapshot = json.loads(json.dumps(base))
            metrics["baseline_version"] = base["version"]
            metrics["baseline_standards"] = len(base["parameters"]["standards"])
            rows.append(
                _row(
                    "baseline_report_v1_and_parameter_snapshot",
                    (
                        "generate task kind=generate; v1 parent None adjustments 0; "
                        "ok+consistent; snapshot 380000 / 3 meals / 27 standards / 3 capacities"
                    ),
                    (
                        f"task_kind={generate_task.get('kind')}; "
                        f"source={generate_task.get('source_report_id')}; "
                        f"version={base['version']}; parent={base['parent_report_id']}; "
                        f"status={base['status']}; consistent={base['consistent']}; "
                        f"adjustments={len(base['adjustments'])}; "
                        f"budget={base['parameters']['total_budget_cny']}; "
                        f"meals={sorted(base['parameters']['budget_per_meal_cny'])}; "
                        f"standards={len(base['parameters']['standards'])}; "
                        f"capacities={len(base['parameters']['capacities'])}"
                    ),
                    generate_task.get("kind") == "generate"
                    and generate_task.get("source_report_id") is None
                    and base["status"] == "ok"
                    and base["consistent"] is True
                    and base["version"] == 1
                    and base["parent_report_id"] is None
                    and base["adjustments"] == []
                    and base["parameters"]["total_budget_cny"] == "380000.00"
                    and sorted(base["parameters"]["budget_per_meal_cny"])
                    == ["breakfast", "dinner", "lunch"]
                    and len(base["parameters"]["standards"]) == 27
                    and len(base["parameters"]["capacities"]) == 3,
                )
            )

            budget_resp, budget_task, budget_report = _recalculate(
                client,
                base_id,
                {"budget": {"total_budget_cny": "360000.00"}},
            )
            assert budget_report is not None, budget_resp.text
            budget_id = str(budget_report["id"])
            budget_snapshot = json.loads(json.dumps(budget_report))
            base_unchanged_after_budget = (
                client.get(f"/api/v1/canteen-reports/{base_id}").json() == base_snapshot
            )
            rows.append(
                _row(
                    "budget_recalculation_creates_v2_child",
                    (
                        "202 recalculate task; v2 child of base; ok+consistent; "
                        "total_budget_cents=36000000; one budget adjustment; base immutable"
                    ),
                    (
                        f"status={budget_resp.status_code}; kind={budget_task.get('kind')}; "
                        f"source={budget_task.get('source_report_id') == base_id}; "
                        f"report_status={budget_report['status']}; "
                        f"consistent={budget_report['consistent']}; "
                        f"version={budget_report['version']}; "
                        f"parent={budget_report['parent_report_id'] == base_id}; "
                        f"budget_cents={budget_report['summary']['total_budget_cents']}; "
                        f"snapshot={budget_report['parameters']['total_budget_cny']}; "
                        f"adjustments={len(budget_report['adjustments'])}; "
                        f"base_unchanged={base_unchanged_after_budget}"
                    ),
                    budget_resp.status_code == 202
                    and budget_task.get("status") == "succeeded"
                    and budget_task.get("kind") == "recalculate"
                    and budget_task.get("source_report_id") == base_id
                    and budget_report["id"] != base_id
                    and budget_report["status"] == "ok"
                    and budget_report["consistent"] is True
                    and budget_report["version"] == 2
                    and budget_report["parent_report_id"] == base_id
                    and budget_report["summary"]["total_budget_cents"] == 36_000_000
                    and budget_report["summary"]["nutrition_passed"]
                    == budget_report["summary"]["nutrition_checks"]
                    and budget_report["parameters"]["total_budget_cny"] == "360000.00"
                    and budget_report["adjustments"]
                    == [
                        {
                            "kind": "budget",
                            "target": "total_budget",
                            "before": {"total_budget_cny": "380000.00"},
                            "after": {"total_budget_cny": "360000.00"},
                            "summary": "总预算 ¥380000.00 → ¥360000.00",
                        }
                    ]
                    and base_unchanged_after_budget,
                )
            )

            standard_resp, standard_task, standard_report = _recalculate(
                client,
                base_id,
                {
                    "standards": [
                        {
                            "meal_type": "lunch",
                            "nutrient": "energy_kcal",
                            "min_value": 800,
                            "max_value": 985,
                        }
                    ]
                },
            )
            assert standard_report is not None, standard_resp.text
            standard_id = str(standard_report["id"])
            base_lunch_standard = _standard(base, "lunch", "energy_kcal")
            updated_standard = _standard(standard_report, "lunch", "energy_kcal")
            expected_version = f"{base_lunch_standard['version']}+recalc-v2"
            lunch_energy = [
                check
                for check in standard_report["nutrition_checks"]
                if check["meal"] == "lunch" and check["nutrient"] == "energy_kcal"
            ]
            max_lunch_energy = max(check["actual"] for check in lunch_energy)
            min_lunch_energy = min(check["actual"] for check in lunch_energy)
            rows.append(
                _row(
                    "standard_recalculation_tightens_nutrition_window",
                    (
                        "v2 child; lunch energy snapshot [800, 985] version +recalc-v2; "
                        "all 28 lunch checks within window; one standard adjustment"
                    ),
                    (
                        f"status={standard_resp.status_code}; "
                        f"kind={standard_task.get('kind')}; "
                        f"report_status={standard_report['status']}; "
                        f"consistent={standard_report['consistent']}; "
                        f"version={standard_report['version']}; "
                        f"parent={standard_report['parent_report_id'] == base_id}; "
                        f"window=[{updated_standard['min_value']},"
                        f"{updated_standard['max_value']}]; "
                        f"std_version={updated_standard['version']}; "
                        f"checks={len(lunch_energy)}; "
                        f"actual=[{min_lunch_energy}, {max_lunch_energy}]; "
                        f"adjustments={[item['kind'] for item in standard_report['adjustments']]}"
                    ),
                    standard_resp.status_code == 202
                    and standard_task.get("kind") == "recalculate"
                    and standard_report["id"] not in {base_id, budget_id}
                    and standard_report["status"] == "ok"
                    and standard_report["consistent"] is True
                    and standard_report["version"] == 2
                    and standard_report["parent_report_id"] == base_id
                    and updated_standard["min_value"] == 800
                    and updated_standard["max_value"] == 985
                    and updated_standard["version"] == expected_version
                    and len(lunch_energy) == 28
                    and all(800 <= check["actual"] <= 985 for check in lunch_energy)
                    and [item["kind"] for item in standard_report["adjustments"]]
                    == ["standard"]
                    and standard_report["summary"]["nutrition_passed"]
                    == standard_report["summary"]["nutrition_checks"],
                )
            )
            metrics["standard_max_lunch_energy"] = round(max_lunch_energy, 4)

            capacity_resp, capacity_task, capacity_report = _recalculate(
                client,
                base_id,
                {"capacities": [{"meal_type": "lunch", "labor_count": 5}]},
            )
            assert capacity_report is not None, capacity_resp.text
            capacity_id = str(capacity_report["id"])
            lunch_capacity = _capacity(capacity_report, "lunch")
            lunch_capacity_rows = [
                row for row in capacity_report["capacity"] if row["meal"] == "lunch"
            ]
            labor_minutes = sorted(
                {row["labor_capacity_minutes"] for row in lunch_capacity_rows}
            )
            rows.append(
                _row(
                    "capacity_recalculation_updates_labor_capacity",
                    (
                        "v2 child; lunch labor_count 10->5 in snapshot; all 28 lunch capacity "
                        "rows show 600 labor minutes; one capacity adjustment"
                    ),
                    (
                        f"status={capacity_resp.status_code}; "
                        f"kind={capacity_task.get('kind')}; "
                        f"report_status={capacity_report['status']}; "
                        f"consistent={capacity_report['consistent']}; "
                        f"version={capacity_report['version']}; "
                        f"parent={capacity_report['parent_report_id'] == base_id}; "
                        f"labor_count={lunch_capacity['labor_count']}; "
                        f"lunch_rows={len(lunch_capacity_rows)}; "
                        f"labor_minutes={labor_minutes}; "
                        f"adjustments={[item['kind'] for item in capacity_report['adjustments']]}"
                    ),
                    capacity_resp.status_code == 202
                    and capacity_task.get("kind") == "recalculate"
                    and capacity_report["id"] not in {base_id, budget_id, standard_id}
                    and capacity_report["status"] == "ok"
                    and capacity_report["consistent"] is True
                    and capacity_report["version"] == 2
                    and capacity_report["parent_report_id"] == base_id
                    and lunch_capacity["labor_count"] == 5
                    and len(lunch_capacity_rows) == 28
                    and labor_minutes == [600]
                    and [item["kind"] for item in capacity_report["adjustments"]]
                    == ["capacity"]
                    and "用工人数 10 → 5" in capacity_report["adjustments"][0]["summary"]
                    and capacity_report["summary"]["nutrition_passed"]
                    == capacity_report["summary"]["nutrition_checks"],
                )
            )

            day_one = next(day for day in base["menu"] if day["day"] == 1)
            base_lunch = next(
                meal for meal in day_one["meals"] if meal["meal"] == "lunch"
            )
            from_dish = next(
                dish for dish in base_lunch["dishes"] if dish["slot"] == "main"
            )
            lunch_scheduled = {dish["dish_id"] for dish in base_lunch["dishes"]}
            week_usage: dict[str, int] = {}
            for day in base["menu"]:
                if day["day"] > 7:
                    continue
                for meal in day["meals"]:
                    for dish in meal["dishes"]:
                        dish_id = dish["dish_id"]
                        week_usage[dish_id] = week_usage.get(dish_id, 0) + 1
            equipment = set(catalog.capacity("lunch").equipment)
            to_dish_id = min(
                (
                    dish_id
                    for dish_id in facts
                    if dish_id != from_dish["dish_id"]
                    and dish_id not in lunch_scheduled
                    and week_usage.get(dish_id, 0) < catalog.canteen.max_dish_per_week
                    and facts[dish_id].slot == "main"
                    and "lunch" in facts[dish_id].dish.meal_types
                    and set(facts[dish_id].equipment) <= equipment
                ),
                key=lambda dish_id: (facts[dish_id].cost_cents_per_serving, dish_id),
            )
            swap_payload = {
                "dish_swaps": [
                    {
                        "day": 1,
                        "meal": "lunch",
                        "from_dish_id": from_dish["dish_id"],
                        "to_dish_id": to_dish_id,
                    }
                ]
            }
            swap_resp, swap_task, swap_report = _recalculate(
                client, base_id, swap_payload
            )
            assert swap_report is not None, swap_resp.text
            swap_id = str(swap_report["id"])
            swapped_lunch = next(
                meal
                for day in swap_report["menu"]
                if day["day"] == 1
                for meal in day["meals"]
                if meal["meal"] == "lunch"
            )
            swapped_ids = {dish["dish_id"] for dish in swapped_lunch["dishes"]}
            rows.append(
                _row(
                    "dish_swap_recalculation_forces_replacement_and_keeps_constraints",
                    (
                        "v2 child; day1 lunch contains to_dish and excludes from_dish; "
                        "ok+consistent; parameters equal base snapshot; one dish_swap adjustment"
                    ),
                    (
                        f"status={swap_resp.status_code}; kind={swap_task.get('kind')}; "
                        f"report_status={swap_report['status']}; "
                        f"consistent={swap_report['consistent']}; "
                        f"version={swap_report['version']}; "
                        f"parent={swap_report['parent_report_id'] == base_id}; "
                        f"from={from_dish['dish_id']}; to={to_dish_id}; "
                        f"to_present={to_dish_id in swapped_ids}; "
                        f"from_present={from_dish['dish_id'] in swapped_ids}; "
                        f"params_equal={swap_report['parameters'] == base['parameters']}; "
                        f"adjustments={[item['kind'] for item in swap_report['adjustments']]}"
                    ),
                    swap_resp.status_code == 202
                    and swap_task.get("kind") == "recalculate"
                    and swap_report["id"]
                    not in {base_id, budget_id, standard_id, capacity_id}
                    and swap_report["status"] == "ok"
                    and swap_report["consistent"] is True
                    and swap_report["version"] == 2
                    and swap_report["parent_report_id"] == base_id
                    and to_dish_id in swapped_ids
                    and from_dish["dish_id"] not in swapped_ids
                    and swap_report["parameters"] == base["parameters"]
                    and len(swap_report["adjustments"]) == 1
                    and swap_report["adjustments"][0]["kind"] == "dish_swap"
                    and swap_report["adjustments"][0]["before"]["from_dish_id"]
                    == from_dish["dish_id"]
                    and swap_report["adjustments"][0]["after"]["to_dish_id"]
                    == to_dish_id
                    and swap_report["summary"]["nutrition_passed"]
                    == swap_report["summary"]["nutrition_checks"]
                    and swap_report["summary"]["capacity_checks"] == 84,
                )
            )
            metrics["swap_from"] = str(from_dish["dish_id"])
            metrics["swap_to"] = str(to_dish_id)

            chain_resp, chain_task, chain_report = _recalculate(
                client,
                budget_id,
                {"capacities": [{"meal_type": "lunch", "labor_count": 5}]},
            )
            assert chain_report is not None, chain_resp.text
            chain_id = str(chain_report["id"])
            budget_unchanged = (
                client.get(f"/api/v1/canteen-reports/{budget_id}").json()
                == budget_snapshot
            )
            chain_lunch_capacity = _capacity(chain_report, "lunch")
            chain_lunch_rows = [
                row for row in chain_report["capacity"] if row["meal"] == "lunch"
            ]
            chain_labor_minutes = sorted(
                {row["labor_capacity_minutes"] for row in chain_lunch_rows}
            )
            rows.append(
                _row(
                    "chained_recalculation_v2_to_v3_inherits_effective_parameters",
                    (
                        "v3 child of budget v2; total budget stays 360000; lunch labor 5; "
                        "only one new capacity adjustment; v2 parent unchanged"
                    ),
                    (
                        f"status={chain_resp.status_code}; kind={chain_task.get('kind')}; "
                        f"report_status={chain_report['status']}; "
                        f"consistent={chain_report['consistent']}; "
                        f"version={chain_report['version']}; "
                        f"parent={chain_report['parent_report_id'] == budget_id}; "
                        f"budget={chain_report['parameters']['total_budget_cny']}; "
                        f"budget_cents={chain_report['summary']['total_budget_cents']}; "
                        f"labor={chain_lunch_capacity['labor_count']}; "
                        f"labor_minutes={chain_labor_minutes}; "
                        f"adjustments={[item['kind'] for item in chain_report['adjustments']]}; "
                        f"parent_unchanged={budget_unchanged}"
                    ),
                    chain_resp.status_code == 202
                    and chain_task.get("status") == "succeeded"
                    and chain_task.get("kind") == "recalculate"
                    and chain_task.get("source_report_id") == budget_id
                    and chain_report["id"]
                    not in {base_id, budget_id, standard_id, capacity_id, swap_id}
                    and chain_report["status"] == "ok"
                    and chain_report["consistent"] is True
                    and chain_report["version"] == 3
                    and chain_report["parent_report_id"] == budget_id
                    and chain_report["parameters"]["total_budget_cny"] == "360000.00"
                    and chain_report["summary"]["total_budget_cents"] == 36_000_000
                    and chain_lunch_capacity["labor_count"] == 5
                    and len(chain_lunch_rows) == 28
                    and chain_labor_minutes == [600]
                    and [item["kind"] for item in chain_report["adjustments"]]
                    == ["capacity"]
                    and "总预算" not in chain_report["adjustments"][0]["summary"]
                    and budget_unchanged,
                )
            )
            metrics["chain_version"] = chain_report["version"]

            infeasible_resp, infeasible_task, infeasible_report = _recalculate(
                client,
                base_id,
                {"budget": {"total_budget_cny": "1.00"}},
            )
            assert infeasible_report is not None, infeasible_resp.text
            infeasible_id = str(infeasible_report["id"])
            conflict_groups = list(
                (infeasible_report.get("conflict_diagnosis") or {}).get(
                    "conflict_groups", []
                )
            )
            metrics["infeasible_conflict_groups"] = conflict_groups
            rows.append(
                _row(
                    "infeasible_recalculation_records_conflict_without_menu",
                    (
                        "202 task succeeds with infeasible v2 child of base; summary None; "
                        "menu []; cost conflict group; adjustment recorded; no fabricated menu"
                    ),
                    (
                        f"status={infeasible_resp.status_code}; "
                        f"kind={infeasible_task.get('kind')}; "
                        f"task_status={infeasible_task.get('status')}; "
                        f"report_status={infeasible_report['status']}; "
                        f"version={infeasible_report['version']}; "
                        f"parent={infeasible_report['parent_report_id'] == base_id}; "
                        f"summary={infeasible_report['summary']}; "
                        f"menu_days={len(infeasible_report['menu'])}; "
                        f"consistent={infeasible_report['consistent']}; "
                        f"conflict_groups={conflict_groups}; "
                        f"budget_snapshot={infeasible_report['parameters']['total_budget_cny']}; "
                        f"adjustments={[item['kind'] for item in infeasible_report['adjustments']]}"
                    ),
                    infeasible_resp.status_code == 202
                    and infeasible_task.get("status") == "succeeded"
                    and infeasible_task.get("kind") == "recalculate"
                    and infeasible_report["id"] != base_id
                    and infeasible_report["status"] == "infeasible"
                    and infeasible_report["version"] == 2
                    and infeasible_report["parent_report_id"] == base_id
                    and infeasible_report["summary"] is None
                    and infeasible_report["menu"] == []
                    and infeasible_report["consistent"] is False
                    and "cost" in conflict_groups
                    and infeasible_report["parameters"]["total_budget_cny"] == "1.00"
                    and [item["kind"] for item in infeasible_report["adjustments"]]
                    == ["budget"]
                    and infeasible_report["adjustments"][0]["summary"]
                    == "总预算 ¥380000.00 → ¥1.00",
                )
            )

            state_before_rejections = _db_state(db_path)
            history_before = client.get("/api/v1/canteens/canteen-800/reports").json()
            missing = client.post(
                "/api/v1/canteen-reports/creport-missing/recalculate",
                json={"budget": {"total_budget_cny": "360000.00"}},
            )
            missing_body = missing.json()
            invalid_payloads: list[dict[str, Any]] = [
                {},
                {"budget": {"total_budget_cny": "360000.00"}, "extra": 1},
                {"budget": {"total_budget_cny": "0"}},
                {
                    "standards": [
                        {
                            "meal_type": "lunch",
                            "nutrient": "energy_kcal",
                            "min_value": 1000,
                            "max_value": 900,
                        }
                    ]
                },
                {"capacities": [{"meal_type": "lunch", "labor_count": 0}]},
            ]
            invalid_statuses: list[int] = []
            invalid_bodies: list[dict[str, Any]] = []
            for payload in invalid_payloads:
                response = client.post(
                    f"/api/v1/canteen-reports/{base_id}/recalculate", json=payload
                )
                invalid_statuses.append(response.status_code)
                invalid_bodies.append(response.json())
            bad_swap = client.post(
                f"/api/v1/canteen-reports/{base_id}/recalculate",
                json={
                    "dish_swaps": [
                        {
                            "day": 1,
                            "meal": "lunch",
                            "from_dish_id": "c_ld_not_in_menu",
                            "to_dish_id": "c_ld_chicken_broccoli",
                        }
                    ]
                },
            )
            from_infeasible = client.post(
                f"/api/v1/canteen-reports/{infeasible_id}/recalculate",
                json={"budget": {"total_budget_cny": "360000.00"}},
            )
            state_after_rejections = _db_state(db_path)
            history_after = client.get("/api/v1/canteens/canteen-800/reports").json()
            rejected_count = 1 + len(invalid_payloads) + 2
            metrics["rejected_count"] = rejected_count
            rows.append(
                _row(
                    "rejected_recalculations_leave_persisted_state_unchanged",
                    (
                        "404 NOT_FOUND for unknown report; 422 FastAPI detail for invalid "
                        "bodies; 422 VALIDATION_ERROR for bad swap and non-ok base; "
                        "DB rows/payload hash and history unchanged"
                    ),
                    (
                        f"missing={missing.status_code}/{missing_body.get('error', {}).get('code')}; "
                        f"invalid_statuses={invalid_statuses}; "
                        f"invalid_have_detail={all('detail' in body for body in invalid_bodies)}; "
                        f"bad_swap={bad_swap.status_code}/"
                        f"{bad_swap.json().get('error', {}).get('code')}; "
                        f"bad_swap_msg={bad_swap.json().get('error', {}).get('message')}; "
                        f"from_infeasible={from_infeasible.status_code}/"
                        f"{from_infeasible.json().get('error', {}).get('code')}; "
                        f"db_unchanged={state_before_rejections == state_after_rejections}; "
                        f"history_unchanged={history_before == history_after}"
                    ),
                    missing.status_code == 404
                    and missing.headers.get("content-type") == "application/json"
                    and missing_body.get("error", {}).get("code") == "NOT_FOUND"
                    and missing_body.get("error", {}).get("message")
                    == "unknown canteen report: creport-missing"
                    and invalid_statuses == [422, 422, 422, 422, 422]
                    and all("detail" in body for body in invalid_bodies)
                    and bad_swap.status_code == 422
                    and bad_swap.json().get("error", {}).get("code") == "VALIDATION_ERROR"
                    and "not scheduled"
                    in bad_swap.json().get("error", {}).get("message", "")
                    and from_infeasible.status_code == 422
                    and from_infeasible.json().get("error", {}).get("code")
                    == "VALIDATION_ERROR"
                    and "only consistent ok canteen reports can be recalculated"
                    in from_infeasible.json().get("error", {}).get("message", "")
                    and state_before_rejections == state_after_rejections
                    and history_before == history_after,
                )
            )

            state_before_pdfs = _db_state(db_path)
            base_pdf_resp = client.get(f"/api/v1/canteen-reports/{base_id}/export.pdf")
            budget_pdf_resp = client.get(
                f"/api/v1/canteen-reports/{budget_id}/export.pdf"
            )
            state_after_pdfs = _db_state(db_path)
            base_pages = base_a4 = 0
            base_title = base_text = ""
            v2_pages = v2_a4 = 0
            v2_title = v2_text = ""
            if base_pdf_resp.status_code == 200 and base_pdf_resp.content.startswith(
                b"%PDF-"
            ):
                base_pages, base_a4, base_title, base_text = _pdf_summary(
                    base_pdf_resp.content
                )
            if budget_pdf_resp.status_code == 200 and budget_pdf_resp.content.startswith(
                b"%PDF-"
            ):
                v2_pages, v2_a4, v2_title, v2_text = _pdf_summary(
                    budget_pdf_resp.content
                )
            base_pdf_ok = (
                base_pdf_resp.status_code == 200
                and base_pdf_resp.headers.get("content-type") == PDF_MEDIA_TYPE
                and base_pages >= 8
                and base_a4 == base_pages
                and "修订版本：v1" in base_text
                and "调整记录" not in base_text
            )
            v2_pdf_ok = (
                budget_pdf_resp.status_code == 200
                and budget_pdf_resp.headers.get("content-type") == PDF_MEDIA_TYPE
                and v2_pages >= base_pages
                and v2_a4 == v2_pages
                and "修订版本：v2" in v2_text
                and f"父报告：{base_id}" in v2_text
                and "调整记录" in v2_text
                and "总预算¥380000.00→¥360000.00" in v2_text
                and "报告摘要" in v2_text
                and "独立校验" in v2_text
            )
            metrics["pdf_base_pages"] = base_pages
            metrics["pdf_v2_pages"] = v2_pages
            rows.append(
                _row(
                    "pdf_shows_revision_parent_and_adjustments_only_for_child",
                    (
                        "base PDF all-A4 with 修订版本：v1 and no 调整记录; v2 PDF all-A4 "
                        "with 修订版本：v2, 父报告, 调整记录, budget delta; exports read-only"
                    ),
                    (
                        f"base_status={base_pdf_resp.status_code}; base_pages={base_pages}; "
                        f"base_a4={base_a4}; base_title={base_title}; "
                        f"v2_status={budget_pdf_resp.status_code}; v2_pages={v2_pages}; "
                        f"v2_a4={v2_a4}; v2_title={v2_title}; "
                        f"v2_has_parent={f'父报告：{base_id}' in v2_text}; "
                        f"v2_has_adjustments={'调整记录' in v2_text}; "
                        f"v2_has_delta={'总预算¥380000.00→¥360000.00' in v2_text}; "
                        f"db_unchanged={state_before_pdfs == state_after_pdfs}"
                    ),
                    base_pdf_ok
                    and v2_pdf_ok
                    and state_before_pdfs == state_after_pdfs,
                )
            )

            openapi_resp = client.get("/openapi.json")
            schema = openapi_resp.json() if openapi_resp.status_code == 200 else {}
            paths = schema.get("paths", {})
            recalc_path = "/api/v1/canteen-reports/{report_id}/recalculate"
            recalc_op = paths.get(recalc_path, {}).get("post", {})
            components = schema.get("components", {}).get("schemas", {})
            request_schema: dict[str, Any] = next(
                (
                    value
                    for name, value in components.items()
                    if name.endswith("CanteenRecalculationRequest")
                ),
                {},
            )
            report_schema: dict[str, Any] = components.get("CanteenReport", {})
            task_schema: dict[str, Any] = components.get("CanteenTaskView", {})
            history = client.get("/api/v1/canteens/canteen-800/reports").json()
            history_by_id = {item["id"]: item for item in history}
            expected_lineage = {
                base_id: (1, None),
                budget_id: (2, base_id),
                standard_id: (2, base_id),
                capacity_id: (2, base_id),
                swap_id: (2, base_id),
                chain_id: (3, budget_id),
                infeasible_id: (2, base_id),
            }
            lineage_ok = set(history_by_id) == set(expected_lineage) and all(
                history_by_id[report_id]["version"] == version
                and history_by_id[report_id]["parent_report_id"] == parent
                for report_id, (version, parent) in expected_lineage.items()
            )
            task_detail = client.get(f"/api/v1/canteen-tasks/{budget_task['id']}")
            detail_base = client.get(f"/api/v1/canteen-reports/{base_id}")
            canteen_resp = client.get("/api/v1/canteens/canteen-800")
            metrics["reports_total"] = len(history)
            rows.append(
                _row(
                    "openapi_history_and_task_lineage_expose_recalculation",
                    (
                        "OpenAPI lists POST recalculate 202 + request/report/task fields; "
                        "history has 7 reports with expected version/parent lineage; task "
                        "detail keeps kind/source_report_id; existing detail/canteen routes work"
                    ),
                    (
                        f"openapi={openapi_resp.status_code}; "
                        f"recalc_in_openapi={recalc_path in paths}; "
                        f"responses={sorted(recalc_op.get('responses', {}))}; "
                        f"request_fields={sorted(request_schema.get('properties', {}))}; "
                        f"report_has_fields="
                        f"{set(['version', 'parent_report_id', 'adjustments', 'parameters']) <= set(report_schema.get('properties', {}))}; "
                        f"task_has_fields="
                        f"{set(['kind', 'source_report_id']) <= set(task_schema.get('properties', {}))}; "
                        f"history_count={len(history)}; lineage_ok={lineage_ok}; "
                        f"task_detail={task_detail.status_code}/"
                        f"{task_detail.json().get('kind')}/"
                        f"{task_detail.json().get('source_report_id') == base_id}; "
                        f"detail={detail_base.status_code}; canteen={canteen_resp.status_code}"
                    ),
                    openapi_resp.status_code == 200
                    and recalc_path in paths
                    and "202" in recalc_op.get("responses", {})
                    and {"budget", "standards", "capacities", "dish_swaps"}
                    <= set(request_schema.get("properties", {}))
                    and {"version", "parent_report_id", "adjustments", "parameters"}
                    <= set(report_schema.get("properties", {}))
                    and {"kind", "source_report_id"}
                    <= set(task_schema.get("properties", {}))
                    and len(history) == 7
                    and lineage_ok
                    and task_detail.status_code == 200
                    and task_detail.json().get("kind") == "recalculate"
                    and task_detail.json().get("source_report_id") == base_id
                    and detail_base.status_code == 200
                    and canteen_resp.status_code == 200,
                )
            )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    passed = sum(1 for row in rows if row["passed"])
    summary_doc = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "fixture": (
            "built-in canteen fixture (canteen-800, 60 dishes), temporary SQLite, "
            "real FastAPI app + pypdf text extraction; one baseline menu plus budget, "
            "standard, capacity, dish-swap, chained, infeasible and rejected recalcs"
        ),
        "metrics": {
            "scenarios_total": len(rows),
            "scenarios_passed": passed,
            "all_passed": passed == len(rows),
            "baseline_version": metrics.get("baseline_version"),
            "baseline_standards": metrics.get("baseline_standards"),
            "standard_max_lunch_energy": metrics.get("standard_max_lunch_energy"),
            "swap_from": metrics.get("swap_from"),
            "swap_to": metrics.get("swap_to"),
            "chain_version": metrics.get("chain_version"),
            "infeasible_conflict_groups": metrics.get("infeasible_conflict_groups", []),
            "rejected_count": metrics.get("rejected_count", 0),
            "pdf_base_pages": metrics.get("pdf_base_pages", 0),
            "pdf_v2_pages": metrics.get("pdf_v2_pages", 0),
            "reports_total": metrics.get("reports_total", 0),
        },
        "limitations": [
            (
                "Synthetic fixture probe (built-in canteen-800 fixture, 60 dishes); "
                "not real canteen operations, user analytics or procurement approval."
            ),
            (
                "Verification is real FastAPI + temporary SQLite API/state assertions "
                "plus pypdf text extraction; no frontend UI, browser flow, visual PDF "
                "rendering/print check, PDF/A archival or accessibility tagging was run."
            ),
            (
                "Versioning is immutable DAG-branch semantics: sibling recalcs from the "
                "same parent share a version number with different report ids; not a "
                "globally monotonic version and not FR-C-11 publish/lock/clone."
            ),
            (
                "The async task manager is an in-process ThreadPoolExecutor with a "
                "non-durable queue; cancel/retry semantics are process-local and not "
                "crash-recovery guarantees."
            ),
            (
                "Migration 0009 is covered by a real SQLite Alembic upgrade/downgrade "
                "test; the PostgreSQL live stack was not rebuilt or re-verified here."
            ),
            (
                "No account/authentication system exists: recalculation is scoped by "
                "report_id resource scope; production access-log redaction and reverse "
                "proxy hardening were not verified."
            ),
            (
                "Chinese PDF text uses ReportLab built-in STSong-Light CID font (not "
                "embedded); rendering depends on viewer CJK font support and was not "
                "verified in external viewers."
            ),
        ],
    }
    return summary_doc, rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SCENARIO_FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in SCENARIO_FIELDS})


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g19"))
    args = parser.parse_args(argv)

    summary, rows = run_evaluation()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    cases_path = out_dir / "scenarios.csv"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _write_csv(cases_path, rows)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "command": f"python -m shiheng.evaluation.g19_canteen_recalc_eval --out-dir {out_dir.as_posix()}",
        "files": {
            summary_path.name: {
                "sha256": _sha256(summary_path),
                "bytes": summary_path.stat().st_size,
            },
            cases_path.name: {
                "sha256": _sha256(cases_path),
                "bytes": cases_path.stat().st_size,
            },
        },
        "notes": [
            "Deterministic local fixture probe: no LLM calls; embedder is HashingEmbeddingClient.",
            "Canteen report ids are random per run, so report hashes/ids change on re-run; "
            "scenario rows record booleans/counts rather than raw ids.",
            "summary.json and scenarios.csv are the evidence; manifest records their hashes.",
        ],
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())