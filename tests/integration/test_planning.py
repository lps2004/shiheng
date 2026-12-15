from shiheng.catalog.repository import Catalog
from shiheng.planning.solver import plan_one_day
from shiheng.verifier.verifier import verify_plan


def test_one_day_plan_for_each_household(catalog: Catalog) -> None:
    for household_id in catalog.households:
        plan = plan_one_day(catalog, household_id)
        assert len(plan.days) == 1
        assert len(plan.days[0].items) == 9
        assert plan.total_cost_cents <= catalog.household(household_id).daily_budget_cents
        report = verify_plan(catalog, plan)
        assert report.passed, (household_id, [v.as_dict() for v in report.violations])


def test_plan_has_no_allergens_for_h3(catalog: Catalog) -> None:
    plan = plan_one_day(catalog, "h3")
    household = catalog.household("h3")
    for item in plan.days[0].items:
        allergens = catalog.recipe_allergens(item.recipe_id)
        for member in household.members:
            assert not (member.allergies & allergens), (member.id, item.recipe_id)