from __future__ import annotations

from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.households import generate_households


def _base() -> Catalog:
    return Catalog.from_dir(default_fixture_dir())


def test_generator_is_reproducible_and_sized() -> None:
    first = generate_households(_base(), count=20, seed=7, edge_count=5)
    second = generate_households(_base(), count=20, seed=7, edge_count=5)

    assert len(first) == 20
    assert [item.household.id for item in first] == [item.household.id for item in second]
    assert [item.household.model_dump() for item in first] == [
        item.household.model_dump() for item in second
    ]


def test_generator_split_and_allergy_coverage() -> None:
    rows = generate_households(_base(), count=200, seed=20261215, edge_count=50)
    assert sum(1 for item in rows if item.split == "test") == 150
    assert sum(1 for item in rows if item.split == "edge") == 50
    assert len({item.household.id for item in rows}) == 200

    # 25% of the main test set and every edge household carry an allergy.
    assert sum(
        1
        for item in rows
        if item.split == "test" and any(m.allergies for m in item.household.members)
    ) == 38
    assert all(
        any(m.allergies for m in item.household.members)
        for item in rows
        if item.split == "edge"
    )


def test_generator_respects_budget_and_equipment_floor() -> None:
    rows = generate_households(_base(), count=30, seed=1, edge_count=8)
    floors = {"h1": 430.0, "h2": 650.0, "h3": 930.0}
    for item in rows:
        assert float(item.household.weekly_budget_cny) >= floors[item.template_id]
        assert "wok" in item.household.equipment
        assert item.household.members
        assert all(m.meals_per_day == 3 for m in item.household.members)
        assert item.profile["synthetic"] is True