from decimal import Decimal

import pytest

from shiheng.shared.units import from_cents, nutrient_units, per_100g, to_cents


def test_per_100g() -> None:
    assert per_100g(100, 50) == 50
    assert per_100g(346, 100) == 346
    assert per_100g(0, 100) == 0


def test_per_100g_rejects_negative() -> None:
    with pytest.raises(ValueError):
        per_100g(100, -1)


def test_money_round_trip() -> None:
    assert to_cents(Decimal("12.345")) == 1235
    assert from_cents(1235) == Decimal("12.35")


def test_nutrient_scale() -> None:
    assert nutrient_units(215.55) == 21555
    assert nutrient_units(0) == 0