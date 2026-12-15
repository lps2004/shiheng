import pytest

from shiheng.catalog.repository import Catalog
from shiheng.planning.solver import plan_one_day
from shiheng.verifier.seed_errors import build_seed_error_cases
from shiheng.verifier.verifier import verify_plan


@pytest.fixture(scope="module")
def valid_plan(catalog: Catalog):
    return plan_one_day(catalog, "h3")


def test_valid_plan_passes(catalog: Catalog, valid_plan) -> None:
    report = verify_plan(catalog, valid_plan)
    assert report.passed
    assert report.violations == ()


def test_twenty_seed_errors_are_caught(catalog: Catalog, valid_plan) -> None:
    cases = build_seed_error_cases(valid_plan, catalog)
    assert len(cases) == 20
    failures = []
    for case in cases:
        report = verify_plan(catalog, case.plan)
        if case.expected_code not in report.codes():
            failures.append((case.name, case.expected_code, sorted(report.codes())))
    assert not failures, failures