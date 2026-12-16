from __future__ import annotations

from typing import Any

from shiheng.evaluation.g6_attribution import build_breakdown


def _manifest() -> dict[str, Any]:
    def household(
        hid: str, split: str, *, tight: bool, oven: bool
    ) -> dict[str, Any]:
        return {
            "id": hid,
            "split": split,
            "template_id": "h2",
            "members": 4,
            "budget_cny": 650.0,
            "profile": {
                "tight_budget": tight,
                "has_pantry": False,
                "has_allergy": True,
                "equipment": ["wok", "pot"] + (["oven"] if oven else []),
            },
        }

    return {
        "households": [
            household("a", "test", tight=False, oven=True),
            household("b", "edge", tight=True, oven=False),
            household("c", "edge", tight=True, oven=False),
        ]
    }


def _metrics() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    # a passes all 3; b fails 2 of 3; c fails all 3.
    for passed in ("True", "True", "True"):
        rows.append({"household_id": "a", "split": "test", "passed": passed})
    for passed in ("False", "True", "False"):
        rows.append({"household_id": "b", "split": "edge", "passed": passed})
    for _ in range(2):
        rows.append({"household_id": "c", "split": "edge", "passed": "False"})
    return rows


def test_breakdown_counts_households_by_factor() -> None:
    breakdown = build_breakdown(_manifest(), _metrics())

    assert breakdown["households_total"] == 3
    assert breakdown["failed_household_count"] == 2
    assert breakdown["failed_households"] == ["b", "c"]
    assert breakdown["household_status"] == {
        "a": "pass_all",
        "b": "partial",
        "c": "fail_all",
    }
    assert breakdown["factor_breakdown"]["tight_budget"]["True"] == {
        "households": 2,
        "pass_all": 0,
        "any_fail": 2,
    }
    assert breakdown["factor_breakdown"]["has_oven"]["True"] == {
        "households": 1,
        "pass_all": 1,
        "any_fail": 0,
    }