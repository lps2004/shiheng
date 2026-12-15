"""Unit conversion helpers.

Money is stored as integer cents at solver boundaries; nutrition is scaled by
NUTRIENT_SCALE when converted to integer CP-SAT coefficients.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

NUTRIENT_SCALE = 100
GRAMS_PER_KG = 1000
KCAL_PER_GRAM_FAT = 9.0
KCAL_PER_GRAM_PROTEIN = 4.0
KCAL_PER_GRAM_CARB = 4.0


def to_cents(value: Decimal | float | int) -> int:
    """Convert CNY to integer cents, half-up."""
    d = Decimal(str(value))
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_cents(cents: int) -> Decimal:
    return (Decimal(cents) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def per_100g(value_per_100g: float, grams: float) -> float:
    """Scale a per-100g value to an arbitrary edible gram amount."""
    if grams < 0:
        raise ValueError("grams must be non-negative")
    return value_per_100g * grams / 100.0


def nutrient_units(value: float) -> int:
    """Scale a nutrient value to integer units for CP-SAT."""
    return round(value * NUTRIENT_SCALE)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))