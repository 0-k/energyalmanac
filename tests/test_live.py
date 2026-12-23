"""Checks against the current Ember files. Run with ``pytest -m live``."""

import pytest
from raw_check import assert_profile_matches_raw

import energyalmanac as ea

pytestmark = pytest.mark.live


@pytest.fixture(scope="module", autouse=True)
def current_release(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ENERGYALMANAC_CACHE_DIR", str(tmp_path_factory.mktemp("cache")))
        ea.update("ember")  # raises if a column, label or country is new
        yield


def test_germany_2024_profile_matches_the_raw_file():
    assert_profile_matches_raw("DEU", 2024)


def test_coverage():
    data = ea.get()
    assert data["country"].nunique() >= 200
    assert data["year"].max() >= 2025
