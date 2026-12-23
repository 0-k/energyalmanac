"""Checks against the current source files. Run with ``pytest -m live``."""

import pytest
from raw_check import assert_profile_matches_raw

import energyalmanac as ea

pytestmark = pytest.mark.live


@pytest.fixture(scope="module", autouse=True)
def current_release(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ENERGYALMANAC_CACHE_DIR", str(tmp_path_factory.mktemp("cache")))
        # Both raise if a column, label, product or country is new.
        ea.update("ember")
        ea.update("eia")
        yield


def test_germany_2024_profile_matches_the_raw_file():
    assert_profile_matches_raw("DEU", 2024)


@pytest.mark.parametrize("source", ["ember", "eia"])
def test_coverage(source):
    data = ea.get(source=source)
    assert data["country"].nunique() >= 200
    assert data["year"].max() >= 2025


def test_compare():
    result = ea.compare(country="DEU", year=2024)
    assert result["agrees"].any()
    assert result["difference"].notna().sum() >= 10
