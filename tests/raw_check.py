"""Compare ``profile`` with the raw Ember files, read independently of the loader."""

import csv
import math

import energyalmanac as ea
from energyalmanac import cache

LABELS = {
    "total": "Total generation",
    "fossil": "Fossil",
    "coal_total": "Coal",
    "gas": "Gas",
    "other_fossil": "Other fossil",
    "nuclear": "Nuclear",
    "renewables": "Renewables",
    "hydro": "Hydro",
    "wind": "Wind",
    "solar": "Solar",
    "bioenergy": "Bioenergy",
    "other_renewables": "Other renewables",
}
EUROPEAN_LABELS = {
    "hard_coal": "Hard coal",
    "lignite": "Lignite",
    "onwind": "Onshore wind",
    "offwind": "Offshore wind",
}
COLUMNS = {
    "capacity_GW": "Capacity (GW)",
    "generation_TWh": "Generation (TWh)",
    "emissions_Mt": "Emissions (MtCO2e)",
}


def _raw_rows(name, country, year):
    path = cache.cache_dir() / "ember" / cache.releases("ember")[-1] / name
    with open(path, encoding="utf-8", newline="") as file:
        rows = [r for r in csv.DictReader(file) if (r["ISO 3 code"], r["Year"]) == (country, str(year))]
    return {row["Electricity source"]: row for row in rows}


def assert_profile_matches_raw(country, year):
    raw = _raw_rows("release_generation_yearly_global.csv", country, year)
    european = _raw_rows("release_generation_yearly_lower.csv", country, year)
    expected = {code: raw[label] for code, label in LABELS.items()}
    expected |= {code: european[label] for code, label in EUROPEAN_LABELS.items()}

    table = ea.profile(country, year).set_index("technology")
    assert set(table.index) == set(expected)
    for code, row in expected.items():
        for column, raw_column in COLUMNS.items():
            text = row.get(raw_column, "")
            actual = table.loc[code, column]
            assert math.isnan(actual) if text == "" else actual == float(text), (code, column)
