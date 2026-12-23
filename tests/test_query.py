import pytest
from raw_check import assert_profile_matches_raw

import energyalmanac as ea
from energyalmanac import schema

pytestmark = pytest.mark.usefixtures("ember")


def test_get_accepts_scalars_and_iterables():
    one = ea.get(country="DEU", metric="capacity", technology="solar", year=2024)
    assert len(one) == 1
    many = ea.get(country=("DEU", "KEN"), metric=["capacity"], technology={"solar"}, year=range(2023, 2025))
    assert len(many) == 4
    assert list(many.columns) == schema.COLUMNS
    assert "CC-BY-4.0" in many.attrs["attribution"][0]


def test_get_without_filters_returns_everything():
    schema.validate(ea.get())


def test_result_can_be_changed_without_affecting_the_cache():
    table = ea.get()
    table["value"] = -1.0
    assert (ea.get()["value"].dropna() != -1).all()


@pytest.mark.parametrize(
    "query, message",
    [
        ({"country": "Germany"}, "Did you mean 'DEU'"),
        ({"country": ["DEU", "QQQ"]}, "Unknown country 'QQQ'"),
        ({"technology": "onshore wind"}, "'onwind'"),
        ({"metric": "generaton"}, "Did you mean 'generation'"),
        ({"source": "embr"}, "Did you mean 'ember'"),
        ({"year": 1900}, "The data covers 2023 to 2024"),
        ({"year": "2024"}, "Unknown year '2024'"),
    ],
)
def test_unknown_values_raise_with_suggestions(query, message):
    with pytest.raises(ValueError, match=message):
        ea.get(**query)


@pytest.mark.parametrize(
    "query, message",
    [
        ({"country": "UK"}, "Use ISO 3166-1 alpha-3 codes"),
        ({"technology": "coal"}, "Did you mean 'coal_total' or 'hard_coal'"),
        ({"technology": "wind onshore"}, "Did you mean 'onwind'"),
        ({"metric": "capacity factor"}, "Did you mean 'capacity_factor'"),
    ],
)
def test_suggestions_do_not_mislead(query, message):
    with pytest.raises(ValueError, match=message):
        ea.get(**query)


def test_empty_results_say_what_there_is():
    with pytest.warns(
        UserWarning, match="data for 2023 to 2024 and these technologies: bioenergy, coal_total"
    ):
        ea.get(country="DEU", metric="capacity", technology="onwind")
    with pytest.warns(UserWarning, match="none of these metrics for these countries"):
        ea.get(country="FRA", metric="capacity")


def test_valid_filters_without_data_warn():
    with pytest.warns(UserWarning, match="No data"):
        assert ea.get(country="DEU", technology="pumped_storage").empty


def test_germany_2024_profile_matches_the_raw_file():
    assert_profile_matches_raw("DEU", 2024)


def test_profile_needs_one_country_and_year():
    with pytest.raises(TypeError, match="one country"):
        ea.profile(["DEU", "KEN"], 2024)
    with pytest.raises(TypeError, match="one year"):
        ea.profile("DEU", [2023, 2024])


def test_get_combines_sources(both):
    data = ea.get(source=None)
    assert set(data["source"]) == {"ember", "eia"}
    assert len(data.attrs["attribution"]) == 2
    schema.validate(data)


def test_sources():
    row = ea.sources().set_index("source").loc["ember"]
    assert row["licence"] == "CC-BY-4.0"
    assert row["release"] == "2026-12-01"
    assert len(row["sha256"]) == 2


def test_sources_without_cached_data(tmp_path, monkeypatch):
    monkeypatch.setenv("ENERGYALMANAC_CACHE_DIR", str(tmp_path / "empty"))
    releases = ea.sources().set_index("source")["release"]
    # The LCOE report is part of the package.
    assert releases.pop("nea") == "2025"
    assert releases.isna().all()


def test_unit(ember):
    filters = {"country": "DEU", "technology": "solar", "year": 2024}
    capacity = ea.get(**filters, metric="capacity", unit="MW")
    assert (capacity["value"].item(), capacity["unit"].item()) == (91200, "MW")
    with pytest.raises(ValueError, match="single metric"):
        ea.get(**filters, unit="MW")
    with pytest.raises(ValueError, match="Cannot convert GW"):
        ea.get(**filters, metric="capacity", unit="TWh")
