"""G22 canteen rule-baseline comparison and price-sensitivity evidence.

Runs the real FastAPI app + temporary SQLite on the built-in canteen fixture:
1. The deterministic rule baseline is reproducible without a CP-SAT solver.
2. The baseline passes the independent verifier on every constraint/nutrient check.
3. A report generated with objective=cost is produced by the async API task.
4. GET baseline-comparison returns a fair, independently verified cost gap.
5. Five price shocks re-price both fixed menus and match independent arithmetic.
6. Comparison is read-only and idempotent: no DB rows or payload bytes change.
7. Comparison still works on a published/locked report without mutating it.
8. Unknown and non-ok reports are rejected with no side effects.
9. Parameter-adjusted reports are rejected; default feasibility mode stays compatible.
10. OpenAPI and history expose the objective query and baseline-comparison schema.

Synthetic fixture probe only: the rule baseline is a deterministic 7-day cyclic
heuristic, not a real human/canteen menu or field experiment.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sqlite3
import tempfile
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.canteen.baseline import build_rule_baseline_draft
from shiheng.canteen.catalog import CanteenCatalog, load_canteen_catalog
from shiheng.canteen.verifier import verify_cycle_menu
from shiheng.infrastructure.orm import CanteenReportRow

EVAL_VERSION = "p1-canteen-baseline-eval-v1"
SCENARIO_FIELDS = ("scenario", "expected", "observed", "passed", "detail")
EXPECTED_SHOCKS: tuple[tuple[str, str, Decimal], ...] = (
    ("all_plus_5pct", "all", Decimal("1.05")),
    ("all_minus_5pct", "all", Decimal("0.95")),
    ("protein_plus_10pct", "protein", Decimal("1.10")),
    ("vegetable_plus_10pct", "vegetable", Decimal("1.10")),
    ("grain_plus_10pct", "grain", Decimal("1.10")),
)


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
    for _ in range(400):
        response = client.get(f"/api/v1/canteen-tasks/{task_id}")
        assert response.status_code == 200, response.text
        payload = cast(dict[str, Any], response.json())
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish: {payload}")


def _generate(
    client: TestClient,
    *,
    objective: str | None = None,
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    params = {"objective": objective} if objective is not None else None
    response = client.post("/api/v1/canteens/canteen-800/reports", params=params)
    if response.status_code != 202:
        return response, {}, {}
    task = _wait_task(client, response.json()["id"])
    report: dict[str, Any] = {}
    if task.get("status") == "succeeded" and task.get("report_id"):
        report_resp = client.get(f"/api/v1/canteen-reports/{task['report_id']}")
        if report_resp.status_code == 200:
            report = cast(dict[str, Any], report_resp.json())
    return response, task, report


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


def _payload(db_path: Path, report_id: str) -> str:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            f"SELECT payload FROM {CanteenReportRow.__tablename__} WHERE id = ?",
            (report_id,),
        ).fetchone()
    assert row is not None
    return str(row[0])


def _db_state(db_path: Path) -> tuple[int, str]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT id, payload, published_at, publication_note "
            f"FROM {CanteenReportRow.__tablename__} ORDER BY id"
        ).fetchall()
    digest = hashlib.sha256(
        "\n".join(f"{row[0]}:{row[1]}:{row[2]}:{row[3]}" for row in rows).encode(
            "utf-8"
        )
    ).hexdigest()
    return len(rows), digest


def _history_ids(client: TestClient) -> list[str]:
    response = client.get("/api/v1/canteens/canteen-800/reports")
    assert response.status_code == 200, response.text
    return [str(item["id"]) for item in response.json()]


def _error_code(response: Any) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("code", ""))
    return ""


def _error_message(response: Any) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("message", ""))
    return ""


def _report_entries(report: dict[str, Any]) -> list[tuple[str, int]]:
    entries: list[tuple[str, int]] = []
    for day in report["menu"]:
        for meal in day["meals"]:
            for dish in meal["dishes"]:
                entries.append((str(dish["dish_id"]), int(dish["servings"])))
    return entries


def _independent_shocked_cost_cents(
    catalog: CanteenCatalog,
    entries: list[tuple[str, int]],
    *,
    scope: str,
    factor: Decimal,
) -> int:
    """Independent re-pricing from raw recipes/prices (no domain comparison call)."""
    cache: dict[str, int] = {}
    total_millicents = 0
    for dish_id, servings in entries:
        recipe_id = catalog.dishes[dish_id].recipe_id
        cached = cache.get(recipe_id)
        if cached is None:
            recipe = catalog.recipes[recipe_id]
            total = Decimal("0")
            for ingredient in recipe.ingredients:
                price = catalog.prices[ingredient.food_id]
                category = catalog.foods[ingredient.food_id].category
                multiplier = (
                    factor if scope == "all" or category == scope else Decimal("1")
                )
                total += (
                    price.price_per_kg_cny
                    * Decimal(str(ingredient.grams / 1000.0))
                    * multiplier
                )
            per_serving = total / Decimal(recipe.servings)
            cached = int((per_serving * Decimal(100_000)).to_integral_value())
            cache[recipe_id] = cached
        total_millicents += cached * servings
    return round(total_millicents / 1000)


def run_evaluation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g22-eval-"))
    db_path = temp_dir / "eval.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        auto_create_tables=True,
        default_time_limit_s=5.0,
        solver_workers=4,
    )
    rows: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    rejected_count = 0
    try:
        catalog = load_canteen_catalog()
        with TestClient(create_app(settings, embedder=HashingEmbeddingClient())) as client:
            # 1. Deterministic rule baseline without CP-SAT.
            baseline_draft = build_rule_baseline_draft(catalog)
            baseline_second = build_rule_baseline_draft(catalog)
            baseline_ver = verify_cycle_menu(catalog, baseline_draft)
            baseline_cost = baseline_ver.total_cost_cents
            baseline_entries = len(baseline_draft.entries)
            baseline_unique = len({e.dish_id for e in baseline_draft.entries})
            week_pattern_ok = True
            for first_day in (1, 8, 15, 22):
                expected_pattern = sorted(
                    (e.meal, e.slot, e.dish_id, e.servings)
                    for e in baseline_draft.entries
                    if e.day == 1
                )
                observed_pattern = sorted(
                    (e.meal, e.slot, e.dish_id, e.servings)
                    for e in baseline_draft.entries
                    if e.day == first_day
                )
                if expected_pattern != observed_pattern:
                    week_pattern_ok = False
            metrics["baseline_cost_cents"] = baseline_cost
            metrics["baseline_entries"] = baseline_entries
            metrics["baseline_unique_dishes"] = baseline_unique
            rows.append(
                _row(
                    "rule_baseline_deterministic_without_solver",
                    (
                        "two builds have identical entries/objective; solver=rule-cyclic-7day-v1; "
                        "solve_ms=0; status=feasible; 28 days, 280 entries, 32 unique dishes; "
                        "7-day template repeats across four weeks"
                    ),
                    (
                        f"entries_equal={baseline_draft.entries == baseline_second.entries}; "
                        f"objective_equal={baseline_draft.objective_millicents == baseline_second.objective_millicents}; "
                        f"solver={baseline_draft.solver}; solve_ms={baseline_draft.solve_ms}; "
                        f"status={baseline_draft.status}; days={baseline_draft.days}; "
                        f"entries={baseline_entries}; unique={baseline_unique}; "
                        f"template_weeks_ok={week_pattern_ok}"
                    ),
                    baseline_draft.entries == baseline_second.entries
                    and baseline_draft.objective_millicents
                    == baseline_second.objective_millicents
                    and baseline_draft.solver == "rule-cyclic-7day-v1"
                    and baseline_draft.solver.startswith("rule-")
                    and baseline_draft.solve_ms == 0
                    and baseline_draft.status == "feasible"
                    and baseline_draft.days == 28
                    and baseline_entries == 280
                    and baseline_unique == 32
                    and week_pattern_ok,
                )
            )

            # 2. Independent verifier proves the baseline meets all constraints.
            rows.append(
                _row(
                    "rule_baseline_passes_independent_verifier",
                    (
                        "verifier passed with 0 violations; nutrition 756/756; cost/capacity "
                        "checks 84/84; total cost 35926272 cents within 38000000 budget"
                    ),
                    (
                        f"passed={baseline_ver.passed}; violations={len(baseline_ver.violations)}; "
                        f"nutrition={baseline_ver.nutrition_passed}/{baseline_ver.nutrition_checks}; "
                        f"cost_checks={baseline_ver.cost_checks}; "
                        f"capacity_checks={baseline_ver.capacity_checks}; "
                        f"total_cost_cents={baseline_cost}; "
                        f"budget_cents={catalog.canteen.total_budget_cents}"
                    ),
                    baseline_ver.passed
                    and baseline_ver.violations == ()
                    and baseline_ver.nutrition_checks == 756
                    and baseline_ver.nutrition_passed == 756
                    and baseline_ver.cost_checks == 84
                    and baseline_ver.capacity_checks == 84
                    and baseline_cost == 35_926_272
                    and baseline_cost <= catalog.canteen.total_budget_cents,
                )
            )

            # 3. Cost-objective report through the real async API.
            created_resp, cost_task, cost_report = _generate(client, objective="cost")
            assert cost_report, cost_task
            cost_report_id = str(cost_report["id"])
            cost_report_cost = int(cost_report["summary"]["total_cost_cents"])
            metrics["cost_report_cost_cents"] = cost_report_cost
            metrics["cost_report_solver_status"] = cost_report.get("solver_status")
            metrics["cost_report_solve_ms"] = cost_report.get("solve_ms")
            rows.append(
                _row(
                    "cost_objective_report_generated_via_api",
                    (
                        "POST reports?objective=cost returns 202 and succeeds; report ok+consistent; "
                        "objective_mode=cost; nutrition 756/756; cost below rule baseline; "
                        "solver status optimal or feasible"
                    ),
                    (
                        f"http={created_resp.status_code}; task={cost_task.get('status')}; "
                        f"status={cost_report['status']}; consistent={cost_report['consistent']}; "
                        f"objective_mode={cost_report['objective_mode']}; "
                        f"solver_status={cost_report['solver_status']}; "
                        f"nutrition={cost_report['summary']['nutrition_passed']}/"
                        f"{cost_report['summary']['nutrition_checks']}; "
                        f"cost={cost_report_cost}; baseline={baseline_cost}"
                    ),
                    created_resp.status_code == 202
                    and cost_task.get("status") == "succeeded"
                    and cost_report["status"] == "ok"
                    and cost_report["consistent"] is True
                    and cost_report["objective_mode"] == "cost"
                    and cost_report["solver_status"] in {"optimal", "feasible"}
                    and cost_report["summary"]["nutrition_checks"] == 756
                    and cost_report["summary"]["nutrition_passed"] == 756
                    and cost_report_cost < baseline_cost,
                )
            )

            # 4. Fair baseline-comparison API result.
            cmp_resp = client.get(
                f"/api/v1/canteen-reports/{cost_report_id}/baseline-comparison"
            )
            assert cmp_resp.status_code == 200, cmp_resp.text
            comparison = cast(dict[str, Any], cmp_resp.json())
            delta = baseline_cost - cost_report_cost
            expected_savings = round(delta / baseline_cost * 100, 4)
            fairness = comparison["fairness"]
            fairness_ok = all(
                fairness[key] is True
                for key in (
                    "same_fixture_catalog",
                    "same_parameter_snapshot",
                    "same_meal_rules",
                    "same_nutrition_standards",
                    "same_budget_limits",
                    "same_capacity_labor_limits",
                    "same_repetition_cuisine_rules",
                    "same_diner_count_days",
                    "both_independently_verified",
                    "nutrition_equivalent",
                )
            )
            metrics["delta_cents"] = delta
            metrics["savings_pct"] = expected_savings
            rows.append(
                _row(
                    "comparison_api_returns_fair_cost_gap",
                    (
                        "GET baseline-comparison 200; candidate cost equals report summary; "
                        "baseline cost equals independently verified rule baseline; both verified "
                        "with 756/756 nutrition; fairness all true; delta and savings formula match"
                    ),
                    (
                        f"candidate_cost={comparison['candidate']['total_cost_cents']}; "
                        f"report_cost={cost_report_cost}; "
                        f"baseline_cost={comparison['baseline']['total_cost_cents']}; "
                        f"baseline_expected={baseline_cost}; "
                        f"candidate_verified={comparison['candidate']['verified']}; "
                        f"baseline_verified={comparison['baseline']['verified']}; "
                        f"nutrition={comparison['candidate']['nutrition_passed']}/"
                        f"{comparison['baseline']['nutrition_passed']}/"
                        f"{comparison['candidate']['nutrition_checks']}; "
                        f"delta={comparison['delta_cents']}; savings_pct={comparison['savings_pct']}; "
                        f"fairness_all_true={fairness_ok}; "
                        f"candidate_mode={comparison['candidate']['objective_mode']}; "
                        f"baseline_method={comparison['baseline_method']}; "
                        f"synthetic={comparison['synthetic']}"
                    ),
                    comparison["report_id"] == cost_report_id
                    and comparison["candidate"]["total_cost_cents"] == cost_report_cost
                    and comparison["baseline"]["total_cost_cents"] == baseline_cost
                    and comparison["candidate"]["verified"] is True
                    and comparison["baseline"]["verified"] is True
                    and comparison["candidate"]["nutrition_checks"] == 756
                    and comparison["candidate"]["nutrition_passed"] == 756
                    and comparison["baseline"]["nutrition_checks"] == 756
                    and comparison["baseline"]["nutrition_passed"] == 756
                    and comparison["delta_cents"] == delta
                    and comparison["delta_cents"] > 0
                    and comparison["savings_pct"] == expected_savings
                    and fairness_ok
                    and comparison["candidate"]["objective_mode"] == "cost"
                    and comparison["baseline"]["objective_mode"] == "rule"
                    and comparison["baseline_method"] == "rule-cyclic-7day-v1"
                    and comparison["synthetic"] is True
                    and any("Synthetic fixture" in c for c in comparison["caveats"]),
                )
            )

            # 5. Price sensitivity independently recomputed from raw recipes/prices.
            candidate_entries = _report_entries(cost_report)
            baseline_entries_list = [
                (e.dish_id, e.servings) for e in baseline_draft.entries
            ]
            base_candidate_independent = _independent_shocked_cost_cents(
                catalog, candidate_entries, scope="all", factor=Decimal("1")
            )
            base_baseline_independent = _independent_shocked_cost_cents(
                catalog, baseline_entries_list, scope="all", factor=Decimal("1")
            )
            sensitivity_rows = cast(list[dict[str, Any]], comparison["sensitivity"])
            sensitivity_ok = (
                len(sensitivity_rows) == len(EXPECTED_SHOCKS)
                and base_candidate_independent == cost_report_cost
                and base_baseline_independent == baseline_cost
            )
            for row, (name, scope, factor) in zip(
                sensitivity_rows, EXPECTED_SHOCKS, strict=True
            ):
                expected_candidate = _independent_shocked_cost_cents(
                    catalog, candidate_entries, scope=scope, factor=factor
                )
                expected_baseline = _independent_shocked_cost_cents(
                    catalog, baseline_entries_list, scope=scope, factor=factor
                )
                row_delta = expected_baseline - expected_candidate
                row_savings = round(row_delta / expected_baseline * 100, 4)
                sensitivity_ok = sensitivity_ok and (
                    row["scenario"] == name
                    and row["scope"] == scope
                    and row["factor"] == float(factor)
                    and row["candidate_cost_cents"] == expected_candidate
                    and row["baseline_cost_cents"] == expected_baseline
                    and row["delta_cents"] == row_delta
                    and row["savings_pct"] == row_savings
                    and row["candidate_nutrition_pass_rate"] == 1.0
                    and row["baseline_nutrition_pass_rate"] == 1.0
                    and row["nutrition_unchanged"] is True
                    and row_savings > 0
                )
            min_savings = min(row["savings_pct"] for row in sensitivity_rows)
            max_savings = max(row["savings_pct"] for row in sensitivity_rows)
            sensitivity_ok = sensitivity_ok and (
                comparison["sensitivity_min_savings_pct"] == min_savings
                and comparison["sensitivity_max_savings_pct"] == max_savings
            )
            metrics["sensitivity_min_savings_pct"] = min_savings
            metrics["sensitivity_max_savings_pct"] = max_savings
            rows.append(
                _row(
                    "sensitivity_reprices_fixed_menus_with_positive_range",
                    (
                        "five deterministic price shocks match independent re-pricing for both "
                        "menus; delta/savings formulas hold; nutrition stays 1.0/1.0; min/max "
                        "equal row range and savings stay positive across all shocks"
                    ),
                    (
                        f"rows={len(sensitivity_rows)}; base_candidate_match="
                        f"{base_candidate_independent == cost_report_cost}; base_baseline_match="
                        f"{base_baseline_independent == baseline_cost}; all_rows_match="
                        f"{sensitivity_ok}; min_savings_pct={min_savings}; "
                        f"max_savings_pct={max_savings}; response_range="
                        f"[{comparison['sensitivity_min_savings_pct']}, "
                        f"{comparison['sensitivity_max_savings_pct']}]"
                    ),
                    sensitivity_ok,
                )
            )

            # 6. Read-only and idempotent comparison.
            rows_before, digest_before = _db_state(db_path)
            payload_before = _payload(db_path, cost_report_id)
            history_before = _history_ids(client)
            again_resp = client.get(
                f"/api/v1/canteen-reports/{cost_report_id}/baseline-comparison"
            )
            assert again_resp.status_code == 200, again_resp.text
            rows_after, digest_after = _db_state(db_path)
            rows.append(
                _row(
                    "comparison_is_read_only_and_idempotent",
                    (
                        "two GET comparisons return identical JSON; SQLite row count, state "
                        "digest, report payload and history are unchanged"
                    ),
                    (
                        f"responses_equal={again_resp.json() == comparison}; "
                        f"rows={rows_before}->{rows_after}; digest_equal="
                        f"{digest_before == digest_after}; payload_equal="
                        f"{payload_before == _payload(db_path, cost_report_id)}; "
                        f"history_equal={history_before == _history_ids(client)}"
                    ),
                    again_resp.json() == comparison
                    and rows_before == rows_after
                    and digest_before == digest_after
                    and payload_before == _payload(db_path, cost_report_id)
                    and history_before == _history_ids(client),
                )
            )

            # 7. Locked report comparison stays read-only.
            payload_before_publish = _payload(db_path, cost_report_id)
            rows_before_publish, _ = _db_state(db_path)
            publish_resp = client.post(
                f"/api/v1/canteen-reports/{cost_report_id}/publish",
                json={"note": "G22 baseline evidence"},
            )
            assert publish_resp.status_code == 200, publish_resp.text
            locked_compare_resp = client.get(
                f"/api/v1/canteen-reports/{cost_report_id}/baseline-comparison"
            )
            assert locked_compare_resp.status_code == 200, locked_compare_resp.text
            locked_body = cast(dict[str, Any], locked_compare_resp.json())
            locked_report = client.get(
                f"/api/v1/canteen-reports/{cost_report_id}"
            ).json()
            rows_after_locked, _ = _db_state(db_path)
            metrics["cost_report_locked"] = bool(locked_report.get("locked"))
            rows.append(
                _row(
                    "locked_report_comparison_works_without_mutation",
                    (
                        "publish locks report; GET baseline-comparison still 200 with same "
                        "candidate cost; locked true; row count and payload bytes unchanged"
                    ),
                    (
                        f"publish_http={publish_resp.status_code}; locked="
                        f"{locked_report.get('locked')}; compare_http="
                        f"{locked_compare_resp.status_code}; candidate_cost_same="
                        f"{locked_body['candidate']['total_cost_cents'] == cost_report_cost}; "
                        f"rows={rows_before_publish}->{rows_after_locked}; payload_equal="
                        f"{payload_before_publish == _payload(db_path, cost_report_id)}"
                    ),
                    publish_resp.status_code == 200
                    and locked_report.get("locked") is True
                    and locked_compare_resp.status_code == 200
                    and locked_body["candidate"]["total_cost_cents"] == cost_report_cost
                    and rows_before_publish == rows_after_locked
                    and payload_before_publish == _payload(db_path, cost_report_id),
                )
            )

            # 8. Unknown and non-ok report rejections.
            _, default_task, default_report = _generate(client)
            assert default_report, default_task
            default_report_id = str(default_report["id"])
            _, infeasible_task, infeasible_report = _recalculate(
                client,
                default_report_id,
                {"budget": {"total_budget_cny": "1.00"}},
            )
            assert infeasible_report is not None, infeasible_task
            assert infeasible_report["status"] == "infeasible"
            infeasible_id = str(infeasible_report["id"])
            rows_before_reject, digest_before_reject = _db_state(db_path)
            history_before_reject = _history_ids(client)
            unknown_resp = client.get(
                "/api/v1/canteen-reports/nope/baseline-comparison"
            )
            non_ok_resp = client.get(
                f"/api/v1/canteen-reports/{infeasible_id}/baseline-comparison"
            )
            rows_after_reject, digest_after_reject = _db_state(db_path)
            rejected_count += int(unknown_resp.status_code == 404) + int(
                non_ok_resp.status_code == 422
            )
            rows.append(
                _row(
                    "unknown_and_non_ok_reports_rejected_without_side_effects",
                    (
                        "unknown report -> 404 NOT_FOUND; infeasible report -> 422 "
                        "VALIDATION_ERROR; DB state and history unchanged by rejected calls"
                    ),
                    (
                        f"unknown={unknown_resp.status_code}/{_error_code(unknown_resp)}; "
                        f"non_ok={non_ok_resp.status_code}/{_error_code(non_ok_resp)}; "
                        f"rows={rows_before_reject}->{rows_after_reject}; digest_equal="
                        f"{digest_before_reject == digest_after_reject}; history_equal="
                        f"{history_before_reject == _history_ids(client)}"
                    ),
                    unknown_resp.status_code == 404
                    and _error_code(unknown_resp) == "NOT_FOUND"
                    and non_ok_resp.status_code == 422
                    and _error_code(non_ok_resp) == "VALIDATION_ERROR"
                    and rows_before_reject == rows_after_reject
                    and digest_before_reject == digest_after_reject
                    and history_before_reject == _history_ids(client),
                )
            )

            # 9. Parameter-adjusted report rejected; default feasibility mode works.
            default_cmp_resp = client.get(
                f"/api/v1/canteen-reports/{default_report_id}/baseline-comparison"
            )
            assert default_cmp_resp.status_code == 200, default_cmp_resp.text
            default_cmp = cast(dict[str, Any], default_cmp_resp.json())
            _, adjusted_task, adjusted_report = _recalculate(
                client,
                default_report_id,
                {"budget": {"total_budget_cny": "360000.00"}},
            )
            assert adjusted_report is not None, adjusted_task
            adjusted_id = str(adjusted_report["id"])
            rows_before_adjusted_reject, digest_before_adjusted_reject = _db_state(
                db_path
            )
            adjusted_resp = client.get(
                f"/api/v1/canteen-reports/{adjusted_id}/baseline-comparison"
            )
            rows_after_adjusted_reject, digest_after_adjusted_reject = _db_state(
                db_path
            )
            rejected_count += int(adjusted_resp.status_code == 422)
            rows.append(
                _row(
                    "parameter_adjusted_report_rejected_and_feasible_mode_compatible",
                    (
                        "default report objective_mode=feasible compares 200 with feasibility "
                        "caveat; recalculated 360000 budget differs from fixture snapshot -> "
                        "422 VALIDATION_ERROR fixture-identical; DB state unchanged"
                    ),
                    (
                        f"default_mode={default_report['objective_mode']}; "
                        f"default_compare_http={default_cmp_resp.status_code}; "
                        f"default_candidate_mode={default_cmp['candidate']['objective_mode']}; "
                        f"default_feasibility_caveat="
                        f"{any('feasibility mode' in c for c in default_cmp['caveats'])}; "
                        f"adjusted_param_budget="
                        f"{adjusted_report['parameters']['total_budget_cny']}; "
                        f"adjusted_http={adjusted_resp.status_code}/"
                        f"{_error_code(adjusted_resp)}; message_fixture="
                        f"{'fixture-identical' in _error_message(adjusted_resp)}; "
                        f"rows={rows_before_adjusted_reject}->{rows_after_adjusted_reject}; "
                        f"digest_equal={digest_before_adjusted_reject == digest_after_adjusted_reject}"
                    ),
                    default_report["objective_mode"] == "feasible"
                    and default_cmp_resp.status_code == 200
                    and default_cmp["candidate"]["objective_mode"] == "feasible"
                    and any(
                        "feasibility mode" in caveat
                        for caveat in default_cmp["caveats"]
                    )
                    and adjusted_report["parameters"]["total_budget_cny"] == "360000.00"
                    and adjusted_resp.status_code == 422
                    and _error_code(adjusted_resp) == "VALIDATION_ERROR"
                    and "fixture-identical" in _error_message(adjusted_resp)
                    and rows_before_adjusted_reject == rows_after_adjusted_reject
                    and digest_before_adjusted_reject
                    == digest_after_adjusted_reject,
                )
            )

            # 10. OpenAPI and history.
            openapi_resp = client.get("/openapi.json")
            assert openapi_resp.status_code == 200, openapi_resp.text
            openapi = cast(dict[str, Any], openapi_resp.json())
            paths = cast(dict[str, Any], openapi.get("paths", {}))
            comparison_path = "/api/v1/canteen-reports/{report_id}/baseline-comparison"
            comparison_op = paths.get(comparison_path, {}).get("get", {})
            generate_op = paths.get("/api/v1/canteens/{canteen_id}/reports", {}).get(
                "post", {}
            )
            objective_param: dict[str, Any] = next(
                (
                    p
                    for p in generate_op.get("parameters", [])
                    if p.get("name") == "objective"
                ),
                {},
            )
            components = cast(
                dict[str, Any], openapi.get("components", {}).get("schemas", {})
            )
            comparison_schema = components.get("CanteenBaselineComparison", {})
            report_schema = components.get("CanteenReport", {})
            history = _history_ids(client)
            metrics["reports_total"] = len(history)
            metrics["rejected_count"] = rejected_count
            expected_compare_fields = {
                "report_id",
                "canteen_id",
                "baseline_method",
                "candidate",
                "baseline",
                "delta_cents",
                "savings_pct",
                "fairness",
                "sensitivity",
                "sensitivity_min_savings_pct",
                "sensitivity_max_savings_pct",
                "caveats",
            }
            rows.append(
                _row(
                    "openapi_and_history_expose_comparison_and_objective",
                    (
                        "OpenAPI lists GET baseline-comparison with 200 response, POST reports "
                        "objective query enum feasible/cost, report objective_mode field, "
                        "comparison schema fields; history has exactly four reports"
                    ),
                    (
                        f"openapi_http={openapi_resp.status_code}; comparison_path="
                        f"{comparison_path in paths}; get="
                        f"{bool(comparison_op)}; responses={sorted(comparison_op.get('responses', {}))}; "
                        f"objective_param={objective_param.get('name')}/"
                        f"{objective_param.get('in')}/"
                        f"{sorted(objective_param.get('schema', {}).get('enum', []))}; "
                        f"report_has_objective_mode="
                        f"{'objective_mode' in report_schema.get('properties', {})}; "
                        f"comparison_fields_ok="
                        f"{expected_compare_fields <= set(comparison_schema.get('properties', {}))}; "
                        f"history_count={len(history)}; unique_ids={len(set(history))}"
                    ),
                    openapi_resp.status_code == 200
                    and comparison_path in paths
                    and bool(comparison_op)
                    and "200" in comparison_op.get("responses", {})
                    and objective_param.get("name") == "objective"
                    and objective_param.get("in") == "query"
                    and set(objective_param.get("schema", {}).get("enum", []))
                    == {"feasible", "cost"}
                    and "objective_mode"
                    in report_schema.get("properties", {})
                    and expected_compare_fields
                    <= set(comparison_schema.get("properties", {}))
                    and len(history) == 4
                    and len(set(history)) == 4,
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
            "real FastAPI app; deterministic rule-cyclic-7day-v1 baseline vs "
            "objective=cost report, five price shocks, locked/locked-free read-only "
            "checks and rejected comparison paths"
        ),
        "metrics": {
            "scenarios_total": len(rows),
            "scenarios_passed": passed,
            "all_passed": passed == len(rows),
            "baseline_cost_cents": metrics.get("baseline_cost_cents"),
            "baseline_entries": metrics.get("baseline_entries"),
            "baseline_unique_dishes": metrics.get("baseline_unique_dishes"),
            "cost_report_cost_cents": metrics.get("cost_report_cost_cents"),
            "cost_report_solver_status": metrics.get("cost_report_solver_status"),
            "cost_report_solve_ms": metrics.get("cost_report_solve_ms"),
            "delta_cents": metrics.get("delta_cents"),
            "savings_pct": metrics.get("savings_pct"),
            "sensitivity_min_savings_pct": metrics.get(
                "sensitivity_min_savings_pct"
            ),
            "sensitivity_max_savings_pct": metrics.get(
                "sensitivity_max_savings_pct"
            ),
            "cost_report_locked": metrics.get("cost_report_locked"),
            "reports_total": metrics.get("reports_total", 0),
            "rejected_count": metrics.get("rejected_count", 0),
        },
        "limitations": [
            (
                "Synthetic fixture probe (built-in canteen-800 fixture, 60 dishes); the "
                "rule baseline is a deterministic 7-day cyclic heuristic (minimum dish count "
                "per meal, fixed rotation over nutrition-feasible combinations), not a real "
                "canteen menu, human menu or field experiment."
            ),
            (
                "Nutrition equivalence means both menus pass the same 756 per-meal nutrient "
                "checks on identical standards, not identical nutrient totals inside the "
                "windows; no clinical or regulatory nutrition claim is made."
            ),
            (
                "The cost-objective report uses OR-Tools CP-SAT with the configured 5 s time "
                "limit; solver_status may be feasible rather than proven optimal, and results "
                "can vary with hardware/thread budget."
            ),
            (
                "Sensitivity rows only re-price the two fixed menus under deterministic food "
                "price shocks; they do not re-solve, re-optimize, or model demand/supply or "
                "packaging purchase rounding."
            ),
            (
                "No frontend UI/visualization for baseline comparison was added; verification "
                "is FastAPI + temporary SQLite API/state assertions and independent arithmetic."
            ),
            (
                "No account/authentication system exists: comparison is scoped by report_id "
                "resource scope and read-only; production access control was not verified."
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
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g22"))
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
        "command": (
            "python -m shiheng.evaluation.g22_canteen_baseline_eval "
            f"--out-dir {out_dir.as_posix()}"
        ),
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
            "Report ids and CP-SAT time-limited cost results can vary on re-run; "
            "scenario rows record booleans/counts/costs rather than raw report ids.",
            "summary.json and scenarios.csv are the evidence; manifest records their hashes.",
        ],
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    failed = [row["scenario"] for row in rows if not row["passed"]]
    print(
        json.dumps(
            {
                "out_dir": out_dir.as_posix(),
                "scenarios_total": len(rows),
                "scenarios_passed": len(rows) - len(failed),
                "failed": failed,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())