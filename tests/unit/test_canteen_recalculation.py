from __future__ import annotations

import io
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError as PydanticValidationError
from pypdf import PdfReader

from shiheng.application.canteen_report_pdf import render_canteen_report_pdf
from shiheng.canteen.adjustments import (
    CanteenRecalculationRequest,
    apply_recalculation,
    snapshot_from_catalog,
)
from shiheng.canteen.catalog import load_canteen_catalog
from shiheng.canteen.models import (
    AppliedAdjustment,
    CanteenReport,
    MenuDayView,
    MenuDishView,
    MenuMealView,
    ReportSummary,
)
from shiheng.shared.errors import ValidationError


def _base_report(
    catalog,
    *,
    dishes: tuple[str, ...] = ("c_ld_tomato_egg",),
    status: str = "ok",
    consistent: bool = True,
    data_version: str | None = None,
) -> CanteenReport:
    facts = catalog.facts()
    summary = (
        ReportSummary(
            days=catalog.canteen.days,
            diner_count=catalog.canteen.diner_count,
            entries=len(dishes),
            unique_dishes=len(dishes),
            total_cost_cents=100,
            total_budget_cents=catalog.canteen.total_budget_cents,
            budget_utilization=0.01,
            per_diner_day_cost_cents=1,
            nutrition_checks=0,
            nutrition_passed=0,
            nutrition_pass_rate=1.0,
            capacity_checks=1,
            packaging_items=0,
            packaging_packs=0,
            packaging_cost_cents=0,
            waste_g=0.0,
            waste_rate=0.0,
        )
        if status == "ok"
        else None
    )
    return CanteenReport(
        id="creport-base",
        canteen_id=catalog.canteen.id,
        canteen_name=catalog.canteen.name,
        status=status,  # type: ignore[arg-type]
        created_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
        data_version=data_version or catalog.canteen.data_version,
        synthetic=catalog.canteen.synthetic,
        solver_status="optimal",
        solve_ms=10,
        objective_millicents=0,
        summary=summary,
        menu=[
            MenuDayView(
                day=1,
                cost_cents=100,
                meals=[
                    MenuMealView(
                        meal="lunch",
                        cost_cents_per_serving=100,
                        nutrition_per_serving={"energy_kcal": 800.0},
                        dishes=[
                            MenuDishView(
                                dish_id=dish_id,
                                name=facts[dish_id].name,
                                slot=facts[dish_id].slot,
                                cuisine=facts[dish_id].cuisine,
                                servings=catalog.canteen.diner_count,
                                cost_cents_per_serving=facts[dish_id].cost_cents_per_serving,
                                allergens=facts[dish_id].allergens,
                            )
                            for dish_id in dishes
                        ],
                    )
                ],
            )
        ]
        if status == "ok"
        else [],
        consistent=consistent,
        parameters=snapshot_from_catalog(catalog),
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"budget": {}},
        {"budget": {"total_budget_cny": "0"}},
        {"budget": {"budget_per_meal_cny": {"lunch": "-1"}}},
        {"standards": [{"meal_type": "lunch", "nutrient": "energy_kcal"}]},
        {
            "standards": [
                {"meal_type": "lunch", "nutrient": "unknown", "min_value": 1}
            ]
        },
        {
            "standards": [
                {
                    "meal_type": "lunch",
                    "nutrient": "energy_kcal",
                    "min_value": 900,
                    "max_value": 800,
                }
            ]
        },
        {
            "standards": [
                {
                    "meal_type": "lunch",
                    "nutrient": "energy_kcal",
                    "min_value": 800,
                },
                {
                    "meal_type": "lunch",
                    "nutrient": "energy_kcal",
                    "max_value": 1000,
                },
            ]
        },
        {"capacities": [{"meal_type": "lunch"}]},
        {
            "capacities": [
                {"meal_type": "lunch", "labor_count": 5},
                {"meal_type": "lunch", "available_hours": 1.5},
            ]
        },
        {
            "dish_swaps": [
                {
                    "day": 1,
                    "meal": "lunch",
                    "from_dish_id": "a",
                    "to_dish_id": "a",
                }
            ]
        },
        {
            "dish_swaps": [
                {
                    "day": 1,
                    "meal": "lunch",
                    "from_dish_id": "a",
                    "to_dish_id": "b",
                },
                {
                    "day": 1,
                    "meal": "lunch",
                    "from_dish_id": "c",
                    "to_dish_id": "d",
                },
            ]
        },
        {"budget": {"total_budget_cny": "360000.00"}, "unexpected": 1},
    ],
)
def test_recalculation_request_validation_rejects_bad_payloads(payload: dict) -> None:
    with pytest.raises(PydanticValidationError):
        CanteenRecalculationRequest.model_validate(payload)


def test_apply_recalculation_resolves_all_four_adjustments_without_mutating_base() -> None:
    catalog = load_canteen_catalog()
    base = _base_report(catalog)
    request = CanteenRecalculationRequest.model_validate(
        {
            "budget": {
                "total_budget_cny": "360000.00",
                "budget_per_meal_cny": {"lunch": "6.50"},
            },
            "standards": [
                {
                    "meal_type": "lunch",
                    "nutrient": "energy_kcal",
                    "min_value": 800,
                    "max_value": 985,
                }
            ],
            "capacities": [
                {
                    "meal_type": "lunch",
                    "labor_count": 5,
                    "max_servings_per_hour": 2200,
                }
            ],
            "dish_swaps": [
                {
                    "day": 1,
                    "meal": "lunch",
                    "from_dish_id": "c_ld_tomato_egg",
                    "to_dish_id": "c_ld_chicken_broccoli",
                }
            ],
        }
    )

    prepared = apply_recalculation(catalog, base, request, next_version=2)

    assert [item.kind for item in prepared.adjustments] == [
        "budget",
        "budget",
        "standard",
        "capacity",
        "dish_swap",
    ]
    assert prepared.adjustments[0].summary == "总预算 ¥380000.00 → ¥360000.00"
    assert prepared.adjustments[1].summary == "午餐每餐预算（每人） ¥7.00 → ¥6.50"
    assert "[800, 1000] → [800, 985]" in prepared.adjustments[2].summary
    assert "用工人数 10 → 5" in prepared.adjustments[3].summary
    assert "换菜：第 1 天 午餐" in prepared.adjustments[4].summary
    assert "番茄炒蛋（c_ld_tomato_egg）→ 西兰花鸡胸（c_ld_chicken_broccoli）" in (
        prepared.adjustments[4].summary
    )
    assert prepared.adjustments[4].before == {
        "from_dish_id": "c_ld_tomato_egg",
        "slot": "main",
    }
    assert prepared.adjustments[4].after == {
        "to_dish_id": "c_ld_chicken_broccoli",
        "slot": "main",
    }

    adjusted = prepared.catalog
    assert adjusted.canteen.total_budget_cny == Decimal("360000.00")
    assert adjusted.canteen.budget_per_meal_cny["lunch"] == Decimal("6.50")
    lunch_standard = next(
        item
        for item in adjusted.standards
        if item.meal_type == "lunch" and item.nutrient == "energy_kcal"
    )
    assert (lunch_standard.min_value, lunch_standard.max_value) == (800, 985)
    assert lunch_standard.version == "2026.12+recalc-v2"
    assert adjusted.capacity("lunch").labor_count == 5
    assert adjusted.capacity("lunch").max_servings == 4400
    assert prepared.dish_swaps[0].to_dish_id == "c_ld_chicken_broccoli"

    assert prepared.parameters.total_budget_cny == Decimal("360000.00")
    assert prepared.parameters.budget_per_meal_cny["lunch"] == Decimal("6.50")
    adjusted_capacity = next(
        item for item in prepared.parameters.capacities if item.meal_type == "lunch"
    )
    assert adjusted_capacity.labor_count == 5

    # Source catalog and base report stay untouched.
    assert catalog.canteen.total_budget_cny == Decimal("380000.00")
    assert catalog.canteen.budget_per_meal_cny["lunch"] == Decimal("7.00")
    assert next(
        item for item in catalog.standards
        if item.meal_type == "lunch" and item.nutrient == "energy_kcal"
    ).max_value == 1000
    assert catalog.capacity("lunch").labor_count == 10
    assert base.version == 1
    assert base.adjustments == []
    assert base.parameters == snapshot_from_catalog(catalog)


def test_apply_recalculation_rejects_invalid_base_and_dish_swaps() -> None:
    catalog = load_canteen_catalog()
    budget_request = CanteenRecalculationRequest.model_validate(
        {"budget": {"total_budget_cny": "360000.00"}}
    )
    with pytest.raises(ValidationError, match="only consistent ok"):
        apply_recalculation(
            catalog,
            _base_report(catalog, status="infeasible"),
            budget_request,
            next_version=2,
        )
    with pytest.raises(ValidationError, match="only consistent ok"):
        apply_recalculation(
            catalog,
            _base_report(catalog, consistent=False),
            budget_request,
            next_version=2,
        )
    with pytest.raises(ValidationError, match="data_version"):
        apply_recalculation(
            catalog,
            _base_report(catalog, data_version="old-data"),
            budget_request,
            next_version=2,
        )
    with pytest.raises(ValidationError, match="belongs to canteen"):
        apply_recalculation(
            catalog,
            _base_report(catalog).model_copy(update={"canteen_id": "other"}),
            budget_request,
            next_version=2,
        )
    catalog_without_std = replace(
        catalog,
        standards=tuple(
            item
            for item in catalog.standards
            if not (item.meal_type == "breakfast" and item.nutrient == "energy_kcal")
        ),
    )
    with pytest.raises(ValidationError, match="unknown nutrition standard"):
        apply_recalculation(
            catalog_without_std,
            _base_report(catalog).model_copy(update={"parameters": None}),
            CanteenRecalculationRequest.model_validate(
                {
                    "standards": [
                        {
                            "meal_type": "breakfast",
                            "nutrient": "energy_kcal",
                            "min_value": 400,
                        }
                    ]
                }
            ),
            next_version=2,
        )

    def _swap_request(**overrides: object) -> CanteenRecalculationRequest:
        payload = {
            "day": 1,
            "meal": "lunch",
            "from_dish_id": "c_ld_tomato_egg",
            "to_dish_id": "c_ld_chicken_broccoli",
        }
        payload.update(overrides)
        return CanteenRecalculationRequest.model_validate({"dish_swaps": [payload]})

    with pytest.raises(ValidationError, match="not scheduled"):
        apply_recalculation(
            catalog,
            _base_report(catalog),
            _swap_request(from_dish_id="c_ld_spinach_egg"),
            next_version=2,
        )
    with pytest.raises(ValidationError, match="already scheduled"):
        apply_recalculation(
            catalog,
            _base_report(catalog, dishes=("c_ld_tomato_egg", "c_ld_chicken_broccoli")),
            _swap_request(),
            next_version=2,
        )
    with pytest.raises(ValidationError, match="same slot"):
        apply_recalculation(
            catalog,
            _base_report(catalog),
            _swap_request(to_dish_id="c_ld_potato_sour"),
            next_version=2,
        )
    with pytest.raises(ValidationError, match="not allowed for meal"):
        apply_recalculation(
            catalog,
            _base_report(catalog),
            _swap_request(to_dish_id="c_bf_boiled_egg"),
            next_version=2,
        )
    lunch_without_wok = catalog.capacity("lunch").model_copy(
        update={"equipment": ("pot", "oven", "rice_cooker")}
    )
    catalog_without_wok = replace(
        catalog,
        capacities={**catalog.capacities, "lunch": lunch_without_wok},
    )
    with pytest.raises(ValidationError, match="unavailable equipment"):
        apply_recalculation(
            catalog_without_wok,
            _base_report(catalog),
            _swap_request(),
            next_version=2,
        )
    shorter_catalog = replace(
        catalog,
        canteen=catalog.canteen.model_copy(update={"days": 7}),
    )
    with pytest.raises(ValidationError, match="exceeds canteen cycle days"):
        apply_recalculation(
            shorter_catalog,
            _base_report(catalog),
            _swap_request(day=8),
            next_version=2,
        )


def test_pdf_renders_revision_line_and_escaped_adjustments() -> None:
    catalog = load_canteen_catalog()
    base = _base_report(catalog)
    report = base.model_copy(
        update={
            "version": 2,
            "parent_report_id": "creport-parent",
            "adjustments": [
                AppliedAdjustment(
                    kind="dish_swap",
                    target="dish:1:lunch",
                    before={"from_dish_id": "a"},
                    after={"to_dish_id": "b"},
                    summary="换菜：<炒蛋>&汤 → 西兰花",
                )
            ],
        }
    )

    content = render_canteen_report_pdf(report)
    reader = PdfReader(io.BytesIO(content))
    text = "".join(
        "".join((page.extract_text() or "") for page in reader.pages).split()
    )

    assert "修订版本：v2" in text
    assert "父报告：creport-parent" in text
    assert "调整记录" in text
    assert "换菜：<炒蛋>&汤→西兰花" in text
    assert "本版本在父报告基础上应用了1项调整" in text