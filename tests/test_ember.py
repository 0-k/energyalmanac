import math

import pandas as pd
import pytest

from energyalmanac import schema
from energyalmanac.sources import ember

GLOBAL = "release_generation_yearly_global.csv"
EUROPE = "release_generation_yearly_lower.csv"


@pytest.fixture
def data(raw_dir):
    return ember.load(raw_dir, "2026-12-01")


def value(data, *key):
    rows = data.set_index(["country", "year", "metric", "technology"])["value"]
    return rows.loc[key]


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_regions_are_dropped(data):
    assert set(data["country"]) == {"DEU", "KEN", "LKA", "USA", "ZAF"}


def test_null_and_zero_stay_distinct(data):
    # Sri Lanka has hydro generation but no reported capacity. Kenya reports zero capacity for
    # "Other renewables" although it generates.
    assert math.isnan(value(data, "LKA", 2024, "capacity", "hydro"))
    assert value(data, "LKA", 2024, "generation", "hydro") > 0
    assert value(data, "KEN", 2024, "capacity", "other_renewables") == 0
    assert value(data, "KEN", 2024, "generation", "other_renewables") > 0


def test_european_labels_have_no_capacity(data):
    fine = data[data["technology"].isin(["hard_coal", "lignite", "onwind", "offwind"])]
    assert set(fine["metric"]) == {"generation", "emissions"}
    assert set(fine["country"]) == {"DEU"}


def test_basis(data):
    basis = data.groupby(["metric", "technology"])["basis"].unique().map(list)
    assert basis["capacity", "wind"] == ["net"]
    assert basis["capacity", "solar"] == ["mixed"]
    assert basis["capacity", "coal_total"] == ["mixed"]
    assert basis["generation", "gas"] == ["mixed"]
    assert basis["emissions", "gas"] == ["lifecycle_co2e"]


def test_children_add_up_to_their_parent(data):
    tree = schema.technologies().set_index("code")["parent"]
    germany = data[(data["country"] == "DEU") & (data["metric"] == "generation")]
    for _, rows in germany.groupby("year"):
        values = rows.set_index("technology")["value"]
        sums = values.groupby(tree).sum()
        for parent in ["total", "fossil", "renewables", "coal_total", "wind"]:
            assert sums[parent] == pytest.approx(values[parent], abs=0.005)


def test_changed_header_raises(raw_dir):
    replace(raw_dir / GLOBAL, "Capacity (GW)", "Installed capacity (GW)")
    with pytest.raises(ember.SourceFormatError, match=r"Missing: \['Capacity \(GW\)'\]"):
        ember.load(raw_dir, "2026-12-01")


def test_new_column_raises(raw_dir):
    path = raw_dir / EUROPE
    pd.read_csv(path).assign(Extra=1).to_csv(path, index=False)
    with pytest.raises(ember.SourceFormatError, match=r"New: \['Extra'\]"):
        ember.load(raw_dir, "2026-12-01")


@pytest.mark.parametrize("name", [GLOBAL, EUROPE])
def test_unmapped_label_raises(raw_dir, name):
    replace(raw_dir / name, ",Nuclear,", ",Fusion,")
    with pytest.raises(ember.SourceFormatError, match="Fusion"):
        ember.load(raw_dir, "2026-12-01")


@pytest.mark.parametrize("new", ["Atlantis,ZZZ,", "Atlantis,,"])
def test_unmapped_country_raises(raw_dir, new):
    replace(raw_dir / GLOBAL, "Kenya,KEN,", new)
    with pytest.raises(ember.SourceFormatError, match="Atlantis"):
        ember.load(raw_dir, "2026-12-01")


def test_unknown_area_type_raises(raw_dir):
    replace(raw_dir / GLOBAL, ",Region,", ",Continent,")
    with pytest.raises(ember.SourceFormatError, match="Continent"):
        ember.load(raw_dir, "2026-12-01")
