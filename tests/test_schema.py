import numpy as np
import pandas as pd
import pytest

from energyalmanac import schema


@pytest.fixture
def table():
    # Synthetic values.
    row = ["DEU", 2024, "capacity", "solar", 1.0, "GW", "ember", "2026-12-01", "Solar", "mixed", "unknown"]
    other = ["DEU", 2024, "generation", "solar", np.nan, "TWh", *row[6:]]
    return pd.DataFrame([row, other], columns=schema.COLUMNS)


def test_valid_table_is_returned_unchanged(table):
    pd.testing.assert_frame_equal(schema.validate(table.copy()), table)


@pytest.mark.parametrize(
    "column, value",
    [
        ("country", "Germany"),
        ("metric", "price"),
        ("technology", "Solar"),
        ("unit", "MW"),
        ("source", "unknown"),
        ("release", ""),
        ("source_label", None),
        ("basis", "lifecycle_co2e"),
        ("status", None),
        ("value", np.inf),
    ],
)
def test_invalid_value_raises(table, column, value):
    table.loc[0, column] = value
    with pytest.raises(schema.SchemaError):
        schema.validate(table)


def test_duplicate_key_raises(table):
    with pytest.raises(schema.SchemaError, match="share a key"):
        schema.validate(pd.concat([table, table.iloc[:1]], ignore_index=True))


def test_wrong_columns_raise(table):
    with pytest.raises(schema.SchemaError, match="columns"):
        schema.validate(table.drop(columns="basis"))


@pytest.mark.parametrize(
    "metric, unit, factor", [("capacity", "MW", 1e3), ("generation", "GWh", 1e3), ("emissions", "t", 1e6)]
)
def test_unit_round_trip_keeps_null_and_zero(metric, unit, factor):
    values = np.array([1234.5, np.nan, 0.0])
    converted = schema.to_standard_unit(values, unit, metric)
    np.testing.assert_allclose(converted, values / factor)
    np.testing.assert_allclose(converted * factor, values)


def test_technology_tree_is_consistent():
    tree = schema.technologies()
    assert tree["code"].is_unique
    seen = set()
    for code, parent in zip(tree["code"], tree["parent"]):
        assert parent == "" or parent in seen, f"{code} must come after its parent {parent}"
        seen.add(code)
    assert set(tree.loc[tree["parent"] == "", "code"]) == {"total", "pumped_storage", "low_carbon"}


def test_countries():
    countries = schema.countries()
    assert countries["country"].is_unique and countries["name"].is_unique
    assert countries["country"].str.fullmatch("[A-Z]{3}").all()
    assert "XKX" in set(countries["country"])
    assert "NAM" in set(countries["country"])


def test_ember_mapping_uses_each_technology_once():
    mapping = schema.mapping("ember")
    used = mapping[mapping["code"] != ""]
    assert used["code"].is_unique  # also across the two files
    assert set(used["code"]) <= set(schema.technologies()["code"])
    assert not mapping.duplicated(["file", "source_label"]).any()
    assert set(used.loc[used["file"] == "europe", "code"]) == {"hard_coal", "lignite", "onwind", "offwind"}
    assert (mapping.loc[mapping["code"] == "", "note"] != "").all()  # every exclusion has a reason
