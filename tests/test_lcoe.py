import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import energyalmanac as ea
from energyalmanac import chart, costs, http_api, schema, service

client = TestClient(http_api.app)

#: Countries, minimum, mean, median and maximum LCOE in table 1.2 of the report, for all technologies for
#: which it agrees with the detailed tables, see docs/lcoe.md.
SUMMARY = {
    "nuclear_noak": (10, 56, 78, 81, 87),
    "nuclear_lto": (6, 39, 48, 44, 64),
    "smr_near_term": (11, 94, 147, 146, 191),
    "smr_noak": (9, 64, 91, 84, 121),
    "onwind": (20, 36, 63, 59, 141),
    "offwind": (15, 83, 121, 115, 247),
    "battery": (15, 76, 126, 132, 165),
    "hydro_reservoir": (13, 33, 89, 84, 175),
    "biomass": (15, 86, 159, 135, 397),
    "geothermal": (13, 61, 101, 105, 146),
    "coal": (12, 93, 126, 130, 158),
    "gas_ccgt": (15, 53, 96, 98, 113),
    "gas_ocgt": (13, 158, 237, 240, 299),
    "gas_engine": (13, 211, 317, 329, 371),
    "hydrogen_ccgt": (15, 45, 109, 101, 207),
}


def test_table_is_complete():
    data = ea.lcoe()
    assert len(data) == 302 and data["country"].nunique() == 21
    assert not data.duplicated(["country", "technology", "design"]).any()
    assert set(data["country"]) <= set(schema.countries()["country"])
    assert set(data["technology"]) == set(costs.technologies()["technology"])
    assert set(costs.technologies()["group"]) - {""} <= set(schema.technologies()["code"])
    assert set(costs.MAIN_TECHNOLOGIES) <= set(data["technology"])
    assert data[["value", "investment", "overnight_cost", "capacity_factor"]].notna().all(axis=None)


def test_parts_add_up():
    data = ea.lcoe()
    difference = (data[costs.PARTS].sum(axis=1) - data["value"]).abs()
    # The report corrects the total of solar and batteries for their degradation.
    degrading = data["technology"].isin(["solar_pv", "solar_pv_battery", "battery"])
    assert (difference[~degrading] < 0.0201).all()
    assert (difference[degrading] < 0.02 * data["value"][degrading]).all()


@pytest.mark.parametrize("technology, expected", SUMMARY.items())
def test_statistics_of_the_report(technology, expected):
    data = ea.lcoe(technology=technology)
    values = data["value"].agg(["min", "mean", "median", "max"])
    assert data["country"].nunique() == expected[0]
    assert values.tolist() == pytest.approx(expected[1:], abs=1)


def test_values_and_assumptions():
    (row,) = ea.lcoe("DEU", "coal").to_dict("records")
    assert (row["value"], row["fuel"], row["carbon"], row["unit"]) == (124.29, 30.0, 41.5, "USD/MWh")
    assert (row["discount_rate"], row["carbon_price"], row["price_year"]) == (0.05, 50, "not stated")
    assert pd.isna(ea.lcoe("DEU", "onwind")["fuel"].item())


def test_groups_and_plants():
    assert set(ea.lcoe("FRA", "gas")["technology"]) == {"gas_ccgt", "gas_ccgt_ccus", "gas_ocgt", "gas_engine"}
    assert set(ea.lcoe("FRA", "wind")["technology"]) == {"onwind", "offwind"}
    assert set(ea.lcoe("FRA", ["coal"])["technology"]) == {"coal"}
    # Storage and hydrogen are in no group.
    assert not set(ea.lcoe(technology="total")["technology"]) & {"battery", "pumped_storage", "hydrogen_ccgt"}


def test_unknown_and_missing():
    with pytest.raises(ValueError, match="Did you mean 'DEU'"):
        ea.lcoe("Germany")
    with pytest.raises(ValueError, match="Unknown technology"):
        ea.lcoe(technology="fusion")
    with pytest.warns(UserWarning, match="AUS, BGR"):
        assert ea.lcoe("POL", "coal").empty


def test_service_needs_no_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("ENERGYALMANAC_CACHE_DIR", str(tmp_path / "empty"))
    answer = client.get("/lcoe?country=DEU&country=FRA&technology=onwind").json()
    assert answer == service.get_lcoe(["DEU", "FRA"], "onwind")
    assert [row["value"] for row in answer["rows"]] == [73.10, 68.06]
    for text in ("NEA (2026)", "CC-BY-4.0", costs.DISCLAIMER, schema.CITATION):
        assert text in answer["citation"]
    assert service.list_options()["lcoe"]["countries"] == costs.countries()
    json.dumps(answer)


def test_csv_and_charts():
    table = client.get("/lcoe?country=DEU&format=csv").text.splitlines()
    assert table[0].endswith("citation") and all("OECD" in line for line in table[1:])
    for query in (
        "country=DEU",
        "country=DEU&country=USA",
        "technology=gas_ccgt",
        "country=SVK&technology=nuclear",
    ):
        assert client.get(f"/lcoe?{query}&format=chart").content.startswith(b"\x89PNG")
    response = client.get("/lcoe?country=DEU&technology=battery&technology=coal&format=chart")
    assert response.status_code == 400 and "cannot mix" in response.text


def test_waterfall_of_the_cost_parts(monkeypatch):
    drawn = []
    monkeypatch.setattr(chart, "_waterfall", lambda axes, ends, steps: drawn.append((ends, steps)))
    for country, technology in (("DEU", "coal"), ("DEU", "solar_pv"), ("USA", "battery")):
        url = f"/lcoe?country={country}&technology={technology}&format=waterfall"
        assert client.get(url).content.startswith(b"\x89PNG")
    for ((_, total, _),), steps in drawn:
        assert steps.sum() == pytest.approx(total, abs=0.05)
    response = client.get("/lcoe?country=SVK&technology=smr_noak&format=waterfall")
    assert response.status_code == 400 and "SVK smr_noak BWR; SVK smr_noak PWR" in response.text
