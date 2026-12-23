"""The rules are tested on synthetic tables, and the whole function on the real excerpts."""

import numpy as np
import pandas as pd
import pytest

import energyalmanac as ea
from energyalmanac import comparison as module
from energyalmanac import schema

BASIS = {
    "ember": {"capacity": "mixed", "generation": "mixed"},
    "eia": {"capacity": "unknown", "generation": "net"},
}


def table(source, metric, values, country="DEU", year=2020):
    rows = [
        [country, year, metric, technology, value, schema.UNITS[metric], source, "synthetic", "synthetic"]
        + [BASIS[source][metric], "unknown"]
        for technology, value in values.items()
    ]
    return schema.validate(pd.DataFrame(rows, columns=schema.COLUMNS).astype({"value": float}))


def reasons(metric, ember, eia, technology, country="DEU", year=2020):
    pair = [
        table(source, metric, values, country, year) for source, values in (("ember", ember), ("eia", eia))
    ]
    return module._compare_pair(*pair, technology, module._Context(*pair, ["ember", "eia"]))["reasons"].item()


def test_differences():
    pair = table("ember", "generation", {"gas": 50, "wind": 0}), table(
        "eia", "generation", {"gas": 60, "wind": 1}
    )
    result = module._compare_pair(*pair, None, module._Context(*pair, ["ember", "eia"])).set_index(
        "technology"
    )
    assert result.loc["gas", "difference"] == 10
    assert result.loc["gas", "relative_difference"] == pytest.approx(0.2)
    assert np.isnan(result.loc["wind", "relative_difference"])  # there is no share of zero
    assert not result["agrees"].any()


@pytest.mark.parametrize(
    "technology, ember, eia, expected",
    [
        ("wind", 100, 99.5, []),  # agrees
        ("wind", 0.01, 0.04, []),  # agrees within rounding
        ("wind", 0, 0, []),
        ("wind", 100, 100.01, ["same_value"]),
        ("wind", 100, 98, ["gross_net"]),
        ("wind", 98, 100, ["unexplained"]),  # the net value cannot be the higher one
        ("wind", 100, 95, ["unexplained"]),  # too much for wind
        ("nuclear", 100, 95, ["gross_net"]),
        ("nuclear", 100, 80, ["unexplained"]),
        ("wind", 100, None, ["missing_value"]),
    ],
)
def test_generation(technology, ember, eia, expected):
    assert reasons("generation", {technology: ember}, {technology: eia}, technology) == expected


@pytest.mark.parametrize(
    "ember, eia, storage, expected",
    [
        (5.5, 4.5, 6.3, ["pumped_storage"]),
        (4.5, 5.5, 6.3, ["unexplained"]),  # wrong direction
        (15, 4.5, 6.3, ["unexplained"]),  # more than all pumped storage
        (5.5, 4.5, 0, ["unexplained"]),
    ],
)
def test_pumped_storage_capacity(ember, eia, storage, expected):
    assert (
        reasons("capacity", {"hydro": ember}, {"hydro": eia, "pumped_storage": storage}, "hydro") == expected
    )


def test_pumped_storage_generation_is_negative():
    values = {"hydro": 243, "pumped_storage": -6}
    assert reasons("generation", {"hydro": 237}, values, "hydro") == ["pumped_storage"]


@pytest.mark.parametrize(
    "ember, eia, expected",
    [
        ((50, 10), (55, 6), ["category_scope"]),
        ((50, 10), (40, 6), ["unexplained"]),  # wrong direction
        ((50, 10), (55, 12), ["unexplained"]),  # other fossil does not move the other way
        ((50, 2), (55, 1), ["unexplained"]),  # more than all other fossil
        ((5, 50), (15, 40), ["unexplained"]),  # more than half of the higher value
    ],
)
def test_category_scope(ember, eia, expected):
    names = ("bioenergy", "other_fossil")
    values = dict(zip(names, ember)), dict(zip(names, eia))
    assert reasons("generation", *values, "bioenergy") == expected


@pytest.mark.parametrize(
    "country, ember, eia, expected",
    [
        ("DEU", 100, 110, ["size_threshold"]),
        ("DEU", 100, 140, ["unexplained"]),
        ("DEU", 100, 95, ["gross_net"]),
        ("NOR", 100, 110, ["unexplained"]),  # all Norwegian capacity comes from IRENA
    ],
)
def test_fossil_capacity_depends_on_the_upstream_source(country, ember, eia, expected):
    assert reasons("capacity", {"fossil": ember}, {"fossil": eia}, "fossil", country) == expected


def test_solar_ac_dc():
    assert reasons("capacity", {"solar": 20}, {"solar": 24}, "solar") == ["solar_ac_dc"]
    assert reasons("capacity", {"solar": 20}, {"solar": 40}, "solar") == ["unexplained"]


def test_shared_upstream_depends_on_the_year():
    # Ember takes Colombian generation from EIA until 2022.
    assert reasons("generation", {"gas": 10}, {"gas": 10}, "gas", "COL", 2022) == ["shared_upstream"]
    assert reasons("generation", {"gas": 10}, {"gas": 10}, "gas", "COL", 2023) == ["same_value"]


def vintage(country="DZA", year=2024, before=10.0, technology="wind"):
    """Ember takes Algeria's generation from EIA. The values agree until 2022, unless `before` differs."""
    ember, eia = [], []
    for y in range(2015, 2026):
        ember.append(table("ember", "generation", {technology: 10 if y < 2023 else 15}, country, y))
        eia.append(table("eia", "generation", {technology: before if y == 2020 else 10}, country, y))
    history = [pd.concat(tables, ignore_index=True) for tables in (ember, eia)]
    pair = [values[values["year"] == year] for values in history]
    return module._compare_pair(*pair, technology, module._Context(*history, ["ember", "eia"]))[
        "reasons"
    ].item()


def test_different_vintage():
    assert vintage() == ["different_vintage", "shared_upstream"]
    assert vintage(year=2023) == ["different_vintage", "shared_upstream"]
    assert vintage(year=2022) == ["shared_upstream"]  # still agrees
    assert vintage(before=12.0) == ["unexplained", "shared_upstream"]  # also differed before
    assert vintage(before=12.0, year=2020) == ["unexplained", "shared_upstream"]  # not recent
    assert vintage(country="DEU") == ["unexplained"]  # Germany's values come from Eurostat


def test_only_the_most_detailed_shared_level_is_compared(both):
    result = ea.compare(country="DEU", year=2024)
    capacity = set(result.loc[result["metric"] == "capacity", "technology"])
    generation = set(result.loc[result["metric"] == "generation", "technology"])
    assert "fossil" in capacity and "gas" not in capacity
    assert "gas" in generation and "fossil" not in generation
    assert not {"total", "renewables", "geothermal", "lignite"} & (capacity | generation)


def test_no_double_counting(both):
    for metric, whole in (("capacity", "total"), ("generation", "total")):
        rows = ea.compare(country="DEU", metric=metric, year=2024)
        total = ea.compare(country="DEU", metric=metric, year=2024, technology=whole)
        assert rows["value_a"].sum() == pytest.approx(total["value_a"].item(), abs=0.05)
        assert rows["value_b"].sum() == pytest.approx(total["value_b"].item(), abs=0.05)


def test_real_examples(both):
    result = ea.compare(country=["DEU", "USA", "ZAF"], year=2024)
    result = result.set_index(["country", "metric", "technology"])
    assert result.loc[("DEU", "capacity", "hydro"), "reasons"] == ["pumped_storage"]
    assert result.loc[("USA", "generation", "solar"), "reasons"] == ["shared_upstream"]
    assert result.loc[("USA", "generation", "solar"), "shared_upstream"] == "EIA"
    assert result.loc[("ZAF", "generation", "wind"), "reasons"] == ["unexplained"]
    assert not result.loc[("DEU", "generation", "bioenergy"), "comparable"]
    assert result.loc[("DEU", "generation", "wind"), "comparable"]


def test_generators_work_as_filters(both):
    result = ea.compare(country="DEU", metric="capacity", year=(year for year in (2023, 2024)))
    assert set(result["year"]) == {2023, 2024}
    assert result["value_b"].notna().all()


def test_invalid_arguments(both):
    with pytest.raises(ValueError, match="two different sources"):
        ea.compare(country="DEU", sources=["ember", "ember"])
    with pytest.raises(ValueError, match="'onwind'"):
        ea.compare(country="DEU", technology="onshore wind")


def test_no_shared_data_gives_an_empty_table(both):
    with pytest.warns(UserWarning, match="No data"):  # EIA has no power-sector emissions
        result = ea.compare(country="DEU", metric="emissions", year=2024)
    assert result.empty and list(result.columns) == module.COLUMNS


def test_every_reason_is_explained():
    source = open(module.__file__, encoding="utf-8").read()
    for code in schema.reasons()["code"]:
        assert f'"{code}"' in source


def test_upstream_file():
    upstream = schema.upstream("ember")
    ember_countries = set(upstream["country"])
    assert ember_countries <= set(schema.countries()["country"])
    assert set(upstream["technology"]) - {""} <= set(schema.technologies()["code"])
    # Every country has a default for capacity.
    defaults = upstream[(upstream["metric"] == "capacity") & (upstream["technology"] == "")]
    assert set(defaults["country"]) == ember_countries and defaults["country"].is_unique


@pytest.mark.filterwarnings("ignore:No data")
def test_a_source_without_any_data(both):
    row = ea.compare(country="DEU", metric="emissions", technology="gas", year=2024).iloc[0]
    assert row["reasons"] == ["missing_value"]
    assert (row["source_b"], row["release_b"]) == ("eia", None)
