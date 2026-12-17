"""G24 public-reference calibration for the synthetic canteen fixture.

Builds a traceable, offline-reproducible evidence artifact from curated public
sources (official university/government pages, PDFs and school menus) and
compares them with the built-in canteen-800 fixture as an order-of-magnitude
sanity check only:

1. Normalize public procurement prices to CNY/kg (jin / 500g / package) and
   compare with fixture ingredient prices.
2. Record public menu price ranges next to fixture raw dish costs and the
   fixture per-diner meal/day budgets.
3. Compare public weighed-recipe ingredient gram ranges with fixture recipes.
4. Apply the public policy reference (ingredient spend >= 65% of revenue,
   higher-education basic canteen scope) only as an external budget context.

No fixture file is modified; no LLM or network call is performed at runtime.
The source registry records URL, publisher, date, quote and extracted values
checked on the registry's accessed_date.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shiheng.canteen.catalog import CanteenCatalog, load_canteen_catalog

EVAL_VERSION = "p1-public-reference-calibration-v1"
SCHEMA_VERSION = "g24-public-reference-v1"
REFERENCE_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "reference" / "g24_public_sources.json"
)
CATEGORY_ORDER = ("grain", "meat_fish", "egg", "tofu", "vegetable", "dairy")
FIXTURE_CATEGORY_FOOD_IDS: dict[str, frozenset[str]] = {
    "grain": frozenset({"rice", "noodles", "oats"}),
    "meat_fish": frozenset({"chicken_breast", "pork_loin", "beef", "shrimp", "salmon"}),
    "egg": frozenset({"egg"}),
    "tofu": frozenset({"tofu"}),
    "vegetable": frozenset(
        {
            "potato",
            "sweet_potato",
            "broccoli",
            "spinach",
            "tomato",
            "carrot",
            "mushroom",
            "cabbage",
        }
    ),
    "dairy": frozenset({"milk", "yogurt"}),
}
FOOD_COMPARISON_FIELDS = (
    "fixture_food_id",
    "fixture_price_cny_per_kg",
    "public_min_cny_per_kg",
    "public_max_cny_per_kg",
    "points_count",
    "sources",
    "factor_low",
    "factor_high",
    "within_half_to_3x",
)


class FoodPricePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    fixture_food_id: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    unit: Literal["cny_per_jin", "cny_per_500g", "cny_per_kg", "cny_per_package"]
    package_kg: Decimal | None = Field(default=None, gt=0)
    note: str = ""

    @model_validator(mode="after")
    def _package_requires_kg(self) -> FoodPricePoint:
        if self.unit == "cny_per_package" and self.package_kg is None:
            raise ValueError("package_kg is required for cny_per_package")
        if self.unit != "cny_per_package" and self.package_kg is not None:
            raise ValueError("package_kg is only valid for cny_per_package")
        return self


class MenuPriceRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    category: str = Field(min_length=1)
    min_cny: Decimal = Field(ge=0)
    max_cny: Decimal = Field(ge=0)
    is_free: bool = False

    @model_validator(mode="after")
    def _ordered(self) -> MenuPriceRange:
        if self.max_cny < self.min_cny:
            raise ValueError("max_cny must be >= min_cny")
        if self.is_free and (self.min_cny != 0 or self.max_cny != 0):
            raise ValueError("free menu item must have zero price")
        return self


class PortionRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    category: Literal["grain", "meat_fish", "egg", "tofu", "vegetable", "dairy"]
    min_grams: Decimal = Field(gt=0)
    max_grams: Decimal = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> PortionRange:
        if self.max_grams < self.min_grams:
            raise ValueError("max_grams must be >= min_grams")
        return self


class PolicyRatio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    ratio: Decimal = Field(gt=0, le=1)
    note: str = ""


class ReferenceSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^S\d{2}$")
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    category: Literal["procurement_price", "menu_price", "weighed_recipe", "policy"]
    published_date: str = Field(min_length=1)
    url: str = Field(pattern=r"^https?://")
    accessed_date: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    note: str = ""
    food_prices: list[FoodPricePoint] = Field(default_factory=list)
    menu_prices: list[MenuPriceRange] = Field(default_factory=list)
    portion_ranges: list[PortionRange] = Field(default_factory=list)
    policy_ratios: list[PolicyRatio] = Field(default_factory=list)

    @model_validator(mode="after")
    def _has_observation(self) -> ReferenceSource:
        if not (
            self.food_prices
            or self.menu_prices
            or self.portion_ranges
            or self.policy_ratios
        ):
            raise ValueError(f"source {self.id} has no extracted observation")
        return self


class ReferenceRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(min_length=1)
    accessed_date: str = Field(min_length=1)
    scope_note: str = Field(min_length=1)
    sources: list[ReferenceSource] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids_and_dates(self) -> ReferenceRegistry:
        ids = [source.id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate source id")
        for source in self.sources:
            if source.accessed_date != self.accessed_date:
                raise ValueError(
                    f"source {source.id} accessed_date differs from registry"
                )
        return self


def _round(value: Decimal, digits: int = 2) -> float:
    quantum = Decimal(1).scaleb(-digits)
    return float(value.quantize(quantum, rounding=ROUND_HALF_UP))


def load_reference_registry(path: Path | None = None) -> ReferenceRegistry:
    registry_path = path if path is not None else REFERENCE_PATH
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    registry = ReferenceRegistry.model_validate(payload)
    if registry.schema_version != SCHEMA_VERSION:
        raise ValueError(
            f"unsupported schema_version {registry.schema_version!r}; "
            f"expected {SCHEMA_VERSION!r}"
        )
    return registry


def normalize_food_price_cny_per_kg(point: FoodPricePoint) -> Decimal:
    if point.unit == "cny_per_jin":
        return point.amount * Decimal(2)
    if point.unit == "cny_per_500g":
        return point.amount * Decimal(2)
    if point.unit == "cny_per_kg":
        return point.amount
    if point.package_kg is None:
        raise ValueError("package_kg is required for cny_per_package")
    return point.amount / point.package_kg


def _fixture_catalog() -> CanteenCatalog:
    return load_canteen_catalog()


def _food_price_comparisons(
    registry: ReferenceRegistry,
    catalog: CanteenCatalog,
) -> list[dict[str, Any]]:
    fixture_prices: dict[str, Decimal] = {
        food_id: entry.price_per_kg_cny
        for food_id, entry in catalog.prices.items()
    }
    grouped: dict[str, list[tuple[str, Decimal]]] = defaultdict(list)
    for source in registry.sources:
        for point in source.food_prices:
            if point.fixture_food_id not in fixture_prices:
                raise ValueError(
                    f"source {source.id} references unknown fixture food "
                    f"{point.fixture_food_id!r}"
                )
            grouped[point.fixture_food_id].append(
                (source.id, normalize_food_price_cny_per_kg(point))
            )
    rows: list[dict[str, Any]] = []
    for food_id in sorted(grouped):
        points = grouped[food_id]
        fixture_price = fixture_prices[food_id]
        public_min = min(value for _, value in points)
        public_max = max(value for _, value in points)
        factor_low = fixture_price / public_max
        factor_high = fixture_price / public_min
        rows.append(
            {
                "fixture_food_id": food_id,
                "fixture_price_cny_per_kg": _round(fixture_price, 2),
                "public_min_cny_per_kg": _round(public_min, 2),
                "public_max_cny_per_kg": _round(public_max, 2),
                "points_count": len(points),
                "sources": sorted({source_id for source_id, _ in points}),
                "factor_low": _round(factor_low, 4),
                "factor_high": _round(factor_high, 4),
                "within_half_to_3x": factor_low >= Decimal("0.5")
                and factor_high <= Decimal("3"),
            }
        )
    return rows


def _fixture_portion_ranges(catalog: CanteenCatalog) -> dict[str, tuple[Decimal, Decimal]]:
    ranges: dict[str, tuple[Decimal, Decimal]] = {}
    for category in CATEGORY_ORDER:
        food_ids = FIXTURE_CATEGORY_FOOD_IDS[category]
        grams = [
            sum(
                (
                    Decimal(str(ingredient.grams))
                    for ingredient in recipe.ingredients
                    if ingredient.food_id in food_ids
                ),
                Decimal(0),
            )
            for recipe in catalog.recipes.values()
        ]
        positive = [value for value in grams if value > 0]
        if positive:
            ranges[category] = (min(positive), max(positive))
    return ranges


def _portion_overlap(
    registry: ReferenceRegistry,
    catalog: CanteenCatalog,
) -> list[dict[str, Any]]:
    fixture_ranges = _fixture_portion_ranges(catalog)
    public: dict[str, list[tuple[Decimal, Decimal, str]]] = defaultdict(list)
    for source in registry.sources:
        for item in source.portion_ranges:
            public[item.category].append((item.min_grams, item.max_grams, source.id))
    rows: list[dict[str, Any]] = []
    for category in CATEGORY_ORDER:
        fixture_pair = fixture_ranges.get(category)
        public_points = public.get(category, [])
        if fixture_pair is None and not public_points:
            continue
        public_min = min((p[0] for p in public_points), default=None)
        public_max = max((p[1] for p in public_points), default=None)
        overlap_low: Decimal | None = None
        overlap_high: Decimal | None = None
        overlap = False
        if fixture_pair is not None and public_min is not None and public_max is not None:
            overlap_low = max(fixture_pair[0], public_min)
            overlap_high = min(fixture_pair[1], public_max)
            overlap = overlap_low <= overlap_high
        rows.append(
            {
                "category": category,
                "fixture_min_grams": (
                    _round(fixture_pair[0], 1) if fixture_pair else None
                ),
                "fixture_max_grams": (
                    _round(fixture_pair[1], 1) if fixture_pair else None
                ),
                "public_min_grams": _round(public_min, 1) if public_min else None,
                "public_max_grams": _round(public_max, 1) if public_max else None,
                "overlap": overlap,
                "overlap_grams": (
                    [_round(overlap_low, 1), _round(overlap_high, 1)]
                    if overlap and overlap_low is not None and overlap_high is not None
                    else None
                ),
                "public_sources": sorted({p[2] for p in public_points}),
            }
        )
    return rows


def _menu_price_context(
    registry: ReferenceRegistry,
    catalog: CanteenCatalog,
) -> tuple[dict[str, Any], dict[str, Any]]:
    menu_sources = [s for s in registry.sources if s.category == "menu_price"]
    ranges = [item for source in menu_sources for item in source.menu_prices]
    free_items = [item.label for item in ranges if item.is_free]
    positive = [item for item in ranges if not item.is_free and item.max_cny > 0]
    if not positive:
        raise ValueError("no positive menu price observations")
    non_breakfast = [item for item in positive if item.category != "breakfast"]
    dish_costs = sorted(
        Decimal(fact.cost_millicents) / Decimal(100_000)
        for fact in catalog.facts().values()
    )
    return (
        {
            "public_menu_items_count": len(ranges),
            "positive_menu_items_count": len(positive),
            "free_items": free_items,
            "all_day_min_cny": _round(min(item.min_cny for item in positive), 2),
            "all_day_max_cny": _round(max(item.max_cny for item in positive), 2),
            "non_breakfast_min_cny": (
                _round(min(item.min_cny for item in non_breakfast), 2)
                if non_breakfast
                else None
            ),
            "non_breakfast_max_cny": (
                _round(max(item.max_cny for item in non_breakfast), 2)
                if non_breakfast
                else None
            ),
            "sources": sorted(s.id for s in menu_sources),
        },
        {
            "fixture_dish_raw_cost_min_cny": _round(dish_costs[0], 2),
            "fixture_dish_raw_cost_median_cny": _round(
                Decimal(str(statistics.median(dish_costs))), 2
            ),
            "fixture_dish_raw_cost_max_cny": _round(dish_costs[-1], 2),
            "dishes_count": len(dish_costs),
        },
    )


def _budget_context(
    registry: ReferenceRegistry,
    catalog: CanteenCatalog,
) -> dict[str, Any]:
    canteen = catalog.canteen
    daily_avg = canteen.total_budget_cny / Decimal(canteen.diner_count) / Decimal(
        canteen.days
    )
    meal_cap_sum = sum(
        (canteen.budget_per_meal_cny[meal] for meal in canteen.meals), Decimal(0)
    )
    policy_points = [
        ratio
        for source in registry.sources
        for ratio in source.policy_ratios
    ]
    if not policy_points:
        raise ValueError("no policy ratio available")
    share_floor = policy_points[0].ratio
    return {
        "total_budget_cny": _round(canteen.total_budget_cny, 2),
        "diner_count": canteen.diner_count,
        "days": canteen.days,
        "daily_budget_per_diner_cny": _round(daily_avg, 2),
        "meal_budget_cny": {
            str(meal): _round(canteen.budget_per_meal_cny[meal], 2)
            for meal in canteen.meals
        },
        "meal_cap_sum_cny": _round(meal_cap_sum, 2),
        "policy_ingredient_share_floor": _round(share_floor, 2),
        "policy_source_ids": sorted(
            source.id
            for source in registry.sources
            if source.policy_ratios
        ),
        "implied_daily_revenue_floor_avg_cny": _round(daily_avg / share_floor, 2),
        "implied_daily_revenue_floor_cap_cny": _round(
            meal_cap_sum / share_floor, 2
        ),
    }


def build_summary(
    registry: ReferenceRegistry,
    catalog: CanteenCatalog,
) -> dict[str, Any]:
    source_counts: dict[str, int] = defaultdict(int)
    for source in registry.sources:
        source_counts[source.category] += 1
    comparisons = _food_price_comparisons(registry, catalog)
    menu_context, fixture_cost_context = _menu_price_context(registry, catalog)
    portion_rows = _portion_overlap(registry, catalog)
    budget = _budget_context(registry, catalog)
    all_sources_ready = all(
        source.url.startswith(("http://", "https://"))
        and source.title
        and source.publisher
        and source.published_date
        and source.accessed_date
        and source.quote
        for source in registry.sources
    )
    all_within = all(row["within_half_to_3x"] for row in comparisons)
    return {
        "eval_version": EVAL_VERSION,
        "schema_version": registry.schema_version,
        "accessed_date": registry.accessed_date,
        "scope_note": registry.scope_note,
        "fixture": {
            "canteen_id": catalog.canteen.id,
            "data_version": catalog.canteen.data_version,
            "synthetic": catalog.canteen.synthetic,
        },
        "source_summary": {
            "sources_total": len(registry.sources),
            "by_category": dict(sorted(source_counts.items())),
            "all_have_minimum_evidence": all_sources_ready,
            "source_ids": [source.id for source in registry.sources],
        },
        "food_price_comparisons": {
            "description": (
                "将公开采购价统一换算为 CNY/kg 后与 fixture 食材价格比较；"
                "factor = fixture / public，区间 [factor_low, factor_high] "
                "仅做 0.5–3 倍数量级检查"
            ),
            "mapped_foods": len(comparisons),
            "all_within_half_to_3x": all_within,
            "within_half_to_3x_count": sum(
                1 for row in comparisons if row["within_half_to_3x"]
            ),
            "min_factor": min(row["factor_low"] for row in comparisons),
            "max_factor": max(row["factor_high"] for row in comparisons),
            "rows": comparisons,
        },
        "menu_price_context": {
            "public": menu_context,
            "fixture": fixture_cost_context,
            "note": (
                "公开菜单售价与 fixture 单菜食材成本不是同一口径；"
                "这里只展示量级并列，不把两者当作直接可比或通过/失败判定"
            ),
        },
        "portion_overlap": {
            "description": (
                "fixture 每菜配方按食材类别汇总克重，与公开带量食谱观测范围"
                "（小学/初中午餐）比较；重叠仅说明量级不冲突，不是营养/合规验证"
            ),
            "categories_count": len(portion_rows),
            "overlap_count": sum(1 for row in portion_rows if row["overlap"]),
            "rows": portion_rows,
        },
        "budget_context": budget,
        "invariants": {
            "sources_have_minimum_evidence": all_sources_ready,
            "food_prices_all_within_half_to_3x": all_within,
            "passed": all_sources_ready and all_within,
        },
        "caveats": [
            "公开资料来自不同地区、日期、单位与食堂类型，仅作合成 canteen-800 fixture 的外部量级参考，不是真实企业采购/经营数据。",
            "公开采购价包含高校公示价、政府校园餐监测价与学校下浮核准价；合成 fixture 价格为内置示例价，地区、季节、部位、加工/包装与配送口径不同。",
            "公开菜单售价与 fixture 单菜食材成本口径不同；65% 食材占比来自高校学生食堂基本大伙政策（湖南），不是企业食堂法定标准，仅作预算/营业额换算参考。",
            "公开带量食谱来自小学/初中学生午餐，fixture 为成人企业食堂；克重范围重叠/不重叠（如豆制品）属预期差异，不能当作营养/合规验证或校准通过结论。",
            "G24 不修改 data/canteen、data/fixtures 或 G22/G23 接口与既有数字；不生成真实降本、真实企业基线或全局最优 claim。",
        ],
    }


def _write_comparisons_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(FOOD_COMPARISON_FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "fixture_food_id": row["fixture_food_id"],
                    "fixture_price_cny_per_kg": f"{row['fixture_price_cny_per_kg']:.2f}",
                    "public_min_cny_per_kg": f"{row['public_min_cny_per_kg']:.2f}",
                    "public_max_cny_per_kg": f"{row['public_max_cny_per_kg']:.2f}",
                    "points_count": row["points_count"],
                    "sources": ";".join(row["sources"]),
                    "factor_low": f"{row['factor_low']:.4f}",
                    "factor_high": f"{row['factor_high']:.4f}",
                    "within_half_to_3x": "true" if row["within_half_to_3x"] else "false",
                }
            )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_evaluation(
    out_dir: Path | None = None,
    registry_path: Path | None = None,
) -> dict[str, Any]:
    source_path = registry_path if registry_path is not None else REFERENCE_PATH
    registry = load_reference_registry(source_path)
    catalog = _fixture_catalog()
    summary = build_summary(registry, catalog)
    if out_dir is None:
        return summary

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    comparisons_path = out_dir / "food_price_comparisons.csv"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    rows = summary["food_price_comparisons"]["rows"]
    _write_comparisons_csv(comparisons_path, rows)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "eval_version": EVAL_VERSION,
        "command": (
            "python -m shiheng.evaluation.g24_public_reference_eval "
            f"--out-dir {out_dir.as_posix()}"
        ),
        "inputs": {
            source_path.name: {
                "sha256": _sha256(source_path),
                "bytes": source_path.stat().st_size,
            }
        },
        "files": {
            summary_path.name: {
                "sha256": _sha256(summary_path),
                "bytes": summary_path.stat().st_size,
            },
            comparisons_path.name: {
                "sha256": _sha256(comparisons_path),
                "bytes": comparisons_path.stat().st_size,
            },
        },
        "notes": [
            "Offline reproducible evaluation from the curated public source registry; no network or LLM call at runtime.",
            "Public sources were accessed on 2026-12-17; the registry stores URL, publisher, date, quote and extracted values.",
            "No fixture file is modified; comparisons are external order-of-magnitude references only, not real enterprise baseline or cost-saving claims.",
            "summary.json and food_price_comparisons.csv are the evidence; manifest records input/output hashes.",
        ],
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g24"))
    args = parser.parse_args(argv)

    summary = run_evaluation(out_dir=args.out_dir)
    failed = not summary["invariants"]["passed"]
    print(
        json.dumps(
            {
                "out_dir": args.out_dir.as_posix(),
                "sources_total": summary["source_summary"]["sources_total"],
                "mapped_foods": summary["food_price_comparisons"]["mapped_foods"],
                "within_half_to_3x_count": summary["food_price_comparisons"][
                    "within_half_to_3x_count"
                ],
                "factor_range": [
                    summary["food_price_comparisons"]["min_factor"],
                    summary["food_price_comparisons"]["max_factor"],
                ],
                "portion_overlap": [
                    summary["portion_overlap"]["overlap_count"],
                    summary["portion_overlap"]["categories_count"],
                ],
                "passed": not failed,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())