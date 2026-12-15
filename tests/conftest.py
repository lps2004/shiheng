from pathlib import Path

import pytest

from shiheng.catalog.repository import Catalog, default_fixture_dir


@pytest.fixture(scope="session")
def catalog() -> Catalog:
    return Catalog.from_dir(default_fixture_dir())


@pytest.fixture(scope="session")
def fixture_dir() -> Path:
    return default_fixture_dir()