"""Totals that rest on incomplete fuel data, with synthetic data."""

import numpy as np
import pandas as pd
import pytest

import energyalmanac as ea
from energyalmanac import cache, completeness, schema, service

NAN = np.nan


def statistics(values, metric="generation", country="DEU", first=2000, status="unknown"):
    """Technology -> one value per year."""
    records = [
        (country, first + n, metric, name, value, schema.UNITS[metric], "ember", "x", name, "mixed", status)
        for name, numbers in values.items()
        for n, value in enumerate(numbers)
    ]
    return pd.DataFrame(records, columns=schema.COLUMNS)


def with_total(values, **options):
    """Add fossil, renewables and the total as the sums of what is known, like a source would."""
    table = pd.DataFrame(values)
    names = [name for name in ("coal_total", "gas") if name in table]
    table["fossil"] = table[names].sum(axis=1)
    names = [name for name in ("hydro", "wind", "bioenergy") if name in table]
    table["renewables"] = table[names].sum(axis=1)
    parts = [name for name in ("fossil", "nuclear", "renewables") if name in table]
    table["total"] = table[parts].sum(axis=1)
    return statistics(table.to_dict("list"), **options)


def with_other_country(data):
    """Add a country without gaps, so that a gap of Germany is not one that all countries share."""
    names = ["coal_total", "gas", "nuclear", "hydro", "wind", "bioenergy"]
    return pd.concat([data, with_total(dict.fromkeys(names, (1, 1, 1)), country="USA")])


def incomplete_years(data, technology="total", metric="generation"):
    found = completeness.find(with_other_country(data))
    found = found[(found["technology"] == technology) & (found["metric"] == metric)]
    return sorted(found["year"])


def test_several_technologies_that_start_together_are_a_gap():
    data = with_total({"gas": (30, 40, 40), "coal_total": (NAN, NAN, 300), "nuclear": (NAN, NAN, 150)})
    assert incomplete_years(data) == incomplete_years(data, metric="demand") == [2000, 2001]
    assert incomplete_years(data, "fossil") == [2000, 2001]
    assert incomplete_years(data, "renewables") == []
    missing = completeness.find(with_other_country(data)).query("technology == 'total'")["missing"].iloc[0]
    assert set(missing) == {"coal_total", "nuclear"}


def test_the_first_plant_is_not_a_gap():
    assert incomplete_years(with_total({"gas": (30, 40, 40), "coal_total": (NAN, NAN, 30)})) == []


def test_a_technology_that_disappears_is_a_gap():
    data = with_total({"gas": (30, 40, 40), "bioenergy": (2, NAN, 2)})
    assert incomplete_years(data) == incomplete_years(data, "renewables") == [2001]
    # Not if it is small, or was zero before.
    assert incomplete_years(with_total({"gas": (30, 40, 40), "bioenergy": (0.5, NAN, 0.5)})) == []
    assert incomplete_years(with_total({"gas": (30, 40, 40), "bioenergy": (0, NAN, 2)})) == []


def test_a_gap_that_most_countries_share():
    values = {"gas": (30, 40, 40), "hydro": (5, 5, 5), "wind": (NAN, NAN, 10)}
    codes = schema.countries()["country"].head(20)
    assert incomplete_years(with_total(values)) == []
    data = pd.concat([with_total(values, country=code) for code in codes])
    assert set(completeness.find(data)["country"]) == set(codes)
    # One country of 20 with a value does not change that, but it has no gap itself.
    other = with_total({"gas": (1, 1, 1), "wind": (1, 1, 1)}, country="USA")
    data = pd.concat([data[data["country"] != "USA"], other])
    assert "USA" not in set(completeness.find(data)["country"])
    assert "AFG" in set(completeness.find(data)["country"])


def test_a_total_that_is_only_not_split_is_complete():
    data = statistics({"fossil": (50, 50), "coal_total": (NAN, 30), "gas": (NAN, 20), "total": (50, 50)})
    assert completeness.find(data).empty


@pytest.fixture
def gap(both, monkeypatch):
    """Germany's data for 2023 has only gas, like Ember's for 1985 to 1989."""
    original = cache.read

    def read(source, release=None):
        data = original(source, release).copy()
        rows = (data["country"] == "DEU") & (data["year"] == 2023) & (data["source"] == "ember")
        rows &= data["metric"].isin(["generation", "emissions"])
        gas = data[rows & (data["technology"] == "gas")].set_index("metric")["value"]
        aggregate = rows & data["technology"].isin(["fossil", "total"])
        data.loc[rows & (data["technology"] != "gas"), "value"] = np.nan
        data.loc[aggregate, "value"] = data["metric"].map(gas)
        return data

    monkeypatch.setattr(cache, "read", read)
    monkeypatch.setattr(cache, "read_incomplete", lambda *names: completeness.find(read(*names)))


@pytest.mark.usefixtures("gap")
def test_figures_are_left_out_with_a_reason():
    with pytest.warns(UserWarning, match=r"Incomplete fuel data in Ember.*DEU 2023 \(.*hydro"):
        data = ea.get(country="DEU", metric="emission_intensity", technology=["gas", "total"])
    data = data.set_index(["technology", "year"])
    assert np.isnan(data.loc[("total", 2023), "value"])
    assert data.loc[("total", 2023), "source_label"] == completeness.LABEL
    assert data.loc[("total", 2024), "source_label"] == "Calculated: emissions / generation"
    assert data["value"].notna().sum() == 3
    # A change also needs the year before.
    with pytest.warns(UserWarning, match="Incomplete fuel data"):
        change = ea.get(country="DEU", metric="generation_change", technology="total", year=2024)
    assert np.isnan(change["value"].item())


@pytest.mark.usefixtures("gap")
def test_reported_totals_are_kept_with_a_warning(recwarn):
    ea.get(country="DEU", metric="generation", technology="gas", year=2023)
    ea.get(country="DEU", metric="generation", technology="total", year=2024)
    ea.get(country="KEN", metric="emission_intensity", year=2023)
    assert not [warning for warning in recwarn if "Incomplete" in str(warning.message)]
    with pytest.warns(UserWarning, match="Incomplete fuel data"):
        total = ea.get(country="DEU", metric="generation", technology="total", year=2023)
    assert total["value"].item() > 0


@pytest.mark.usefixtures("gap")
def test_servers_tell_the_reason():
    answer = service.get_statistics("DEU", "emission_intensity", "total")
    assert "DEU 2023" in answer["note"]
    assert answer["rows"][0]["value"] is None
    assert completeness.LABEL in service.get_statistics("DEU", "emission_intensity", "total", format="csv")
    assert "note" not in service.get_statistics("DEU", "emission_intensity", "total", 2024)
    assert "DEU 2023" in service.country_profile("DEU", 2023)["note"]
    assert "DEU 2023" in service.compare_sources("DEU", "generation", year=2023)["note"]
    image = service.get_statistics(["DEU", "KEN"], "emission_intensity", "total", format="chart")
    assert image.startswith(b"\x89PNG")


def test_incomplete_sums_of_ours_are_left_out(ember, monkeypatch):
    data = with_total({"gas": (30, 40, 40), "bioenergy": (4, NAN, 4)}, status="derived")
    monkeypatch.setattr(cache, "read", lambda *names: data)
    monkeypatch.setattr(cache, "read_incomplete", lambda *names: completeness.find(data))
    with pytest.warns(UserWarning, match=r"DEU 2001 \(bioenergy\)"):
        total = ea.get(metric="generation", technology="total").set_index("year")
    assert np.isnan(total.loc[2001, "value"]) and total.loc[2000, "value"] == 34
    assert total.loc[2001, "source_label"] == completeness.LABEL


def test_periods():
    gaps = pd.DataFrame({"country": "DEU", "year": [1985, 1986, 2023], "missing": [("gas",)] * 3})
    assert completeness.describe(gaps) == "DEU 1985 to 1986, 2023 (gas)"
