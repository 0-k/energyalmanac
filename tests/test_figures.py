"""Calculated figures, against Ember's own columns, by hand, and with synthetic edge cases."""

import numpy as np
import pandas as pd
import pytest

import energyalmanac as ea
from energyalmanac import chart, completeness, figures, schema, service


def value(metric, country="DEU", technology="total", year=2024, **filters):
    data = ea.get(country=country, metric=metric, technology=technology, year=year, **filters)
    return data["value"].item()


def synthetic(rows, years=(2023, 2024)):
    """Synthetic statistics: (metric, technology) -> one value per year."""
    records = [
        ("DEU", year, metric, technology, number, schema.UNITS[metric], "ember", "x", "x", "mixed", "unknown")
        for (metric, technology), numbers in rows.items()
        for year, number in zip(years, numbers)
    ]
    return pd.DataFrame(records, columns=schema.COLUMNS)


def calculate(figure, rows, technology="total", years=(2023, 2024)):
    data = figures.calculate(figure, synthetic(rows, years), ["DEU"], list(years))
    return data[data["technology"] == technology].set_index("year")["value"]


@pytest.mark.parametrize(
    "figure, column",
    [
        ("emission_intensity", "Emissions intensity (gCO2e/kWh)"),
        ("generation_share", "Share of generation (%)"),
        ("emissions_share", "Share of emissions (%)"),
    ],
)
def test_figures_match_embers_own_columns(ember, raw_dir, figure, column):
    raw = pd.read_csv(raw_dir / "release_generation_yearly_global.csv")
    raw = raw[["ISO 3 code", "Year", "Electricity source", column]]
    raw.columns = ["country", "year", "source_label", "expected"]
    mapping = schema.mapping("ember").query("file == 'global'")
    raw["technology"] = raw["source_label"].map(mapping.set_index("source_label")["code"])
    both = ea.get(metric=figure).merge(raw, on=["country", "year", "technology"]).dropna(subset="expected")
    assert len(both) > 90
    # Ember divides values that are not rounded, which matters if a total is small.
    np.testing.assert_allclose(both["value"], both["expected"], atol=0.05)


@pytest.mark.usefixtures("ember")
def test_values_calculated_by_hand():
    assert value("full_load_hours", technology="wind") == pytest.approx(137429 / ((69.44 + 72.74) / 2))
    assert value("capacity_factor", technology="wind") == pytest.approx(
        137429 / ((69.44 + 72.74) / 2) / 8784 * 100
    )
    assert value("capacity_added", technology="wind") == pytest.approx(3.30)
    assert value("capacity_share", technology="wind") == pytest.approx(72.74 / 248.18 * 100)
    assert value("generation_change") == pytest.approx((491.819 / 506.72 - 1) * 100)
    assert value("import_share") == pytest.approx(26.27 / 518.089 * 100)
    assert value("generation_share", technology="low_carbon", year=2023) == pytest.approx(
        (277.10 + 7.22) / 506.72 * 100
    )


@pytest.mark.usefixtures("ember")
def test_demand_and_net_imports_are_no_technologies():
    assert value("demand") == 518.089
    assert value("net_imports") == 26.27
    assert set(ea.get(metric=["demand", "net_imports"])["technology"]) == {"total"}
    assert ea.check(country="DEU", year=2024)["metric"].isin(["demand", "net_imports"]).sum() == 0
    with pytest.raises(ValueError, match="Unknown metric 'capacity_factor'"):
        ea.compare(country="DEU", metric="capacity_factor")


def test_every_figure_is_valid_and_labelled(both):
    for figure, unit in schema.figures().set_index("figure")["unit"].items():
        data = ea.get(country=["DEU", "KEN"], metric=figure, year=[2023, 2024], source="ember")
        assert data["value"].notna().any(), figure
        assert set(data["status"]) == {"derived"} and set(data["unit"]) == {unit}
        assert data["source_label"].str.startswith("Calculated: ").all()
        assert data["release"].notna().all()
        assert "pumped_storage" not in set(data["technology"])
    # Reported metrics are unchanged beside calculated ones, and by default there are only reported ones.
    mixed = ea.get(country="DEU", metric=["capacity", "capacity_added"], year=2024)
    pd.testing.assert_frame_equal(
        mixed[mixed["metric"] == "capacity"], ea.get(country="DEU", metric="capacity", year=2024)
    )
    assert set(ea.get()["metric"]) == set(schema.UNITS)


@pytest.mark.filterwarnings("ignore:No data")
def test_years_and_sources_are_kept_apart(both):
    data = ea.get(country="DEU", metric="generation_share", technology="wind", year=2024, source=None)
    assert data["source"].tolist() == ["ember", "eia"]
    # There is no year before the first one.
    assert np.isnan(value("capacity_added", year=2023))
    assert ea.get(country="DEU", metric="capacity_factor", source="eia", technology="gas").empty


def test_missing_and_zero_inputs_give_missing_results():
    fleet = {("capacity", "total"): (1.0, np.nan), ("generation", "total"): (5.0, 5.0)}
    assert np.isnan(calculate("capacity_factor", fleet)[2024])
    zero = {("emissions", "total"): (0.0, 1.0), ("generation", "total"): (0.0, 2.0)}
    assert np.isnan(calculate("emission_intensity", zero)[2023])
    assert calculate("emission_intensity", zero)[2024] == 500
    assert np.isnan(calculate("generation_change", zero)[2024])
    assert np.isnan(calculate("generation_growth", zero)[2024])
    # A gap is not the year before.
    gap = calculate("capacity_added", {("capacity", "total"): (1.0, 2.0)}, years=(2020, 2024))
    assert np.isnan(gap[2024])


def test_impossible_capacity_factors_are_missing():
    # 9 TWh from 1 GW: the generation is from plants that the capacity leaves out.
    fleet = {("capacity", "total"): (1.0, 1.0), ("generation", "total"): (8.0, 9.0)}
    assert np.isnan(calculate("capacity_factor", fleet)[2024])
    assert np.isnan(calculate("full_load_hours", fleet)[2024])


def test_growth():
    values = {("capacity", "total"): (100.0, 0.0, 121.0)}
    growth = calculate("capacity_growth", values, years=(2022, 2023, 2024))
    assert growth.index.tolist() == [2024] and growth[2024] == pytest.approx(10)
    with pytest.raises(ValueError, match="first and the last year"):
        calculate("capacity_growth", {("capacity", "total"): (1.0,)}, years=(2024,))
    with pytest.raises(ValueError, match="first and the last year"):
        figures.calculate("capacity_growth", synthetic(values), ["DEU"], None)


@pytest.mark.usefixtures("ember")
def test_drivers_add_up_to_the_change_in_emissions():
    drivers = value("emissions_volume_effect") + value("emissions_intensity_effect")
    assert drivers == pytest.approx(167.156 - 184.237)


@pytest.mark.usefixtures("ember")
def test_country_shares():
    shares = ea.get(country=["DEU", "KEN"], metric="generation_country_share", technology="total", year=2024)
    assert shares["value"].sum() == pytest.approx(100)
    assert shares["value"].iloc[0] == pytest.approx(491.819 / (491.819 + 14.129) * 100)
    # France is not in the excerpt, so the sum of the group is unknown.
    incomplete = ea.get(country=["DEU", "FRA"], metric="generation_country_share", year=2024)
    assert incomplete["value"].isna().all()
    with pytest.raises(ValueError, match="all countries of the group"):
        ea.get(country="DEU", metric="generation_country_share")


def test_concentration_and_low_carbon_need_a_complete_mix():
    main = {("generation", name): (0.0,) for name in figures.MAIN_TECHNOLOGIES if name != "nuclear"}
    rows = {
        **main,
        ("generation", "gas"): (6.0,),
        ("generation", "wind"): (4.0,),
        ("generation", "fossil"): (6.0,),
        ("generation", "renewables"): (4.0,),
        ("generation", "total"): (10.0,),
    }
    # There is no row for nuclear, but the rest is already complete.
    assert calculate("generation_concentration", rows, years=(2024,))[2024] == pytest.approx(0.36 + 0.16)
    assert calculate("generation_share", rows, "low_carbon", years=(2024,))[2024] == pytest.approx(40)
    rows["generation", "total"] = (12.0,)
    assert np.isnan(calculate("generation_concentration", rows, years=(2024,))[2024])
    assert np.isnan(calculate("generation_share", rows, "low_carbon", years=(2024,))[2024])


@pytest.mark.usefixtures("ember")
def test_top():
    data = ea.get(metric="generation", technology="solar", year=2024, top=2)
    everything = ea.get(metric="generation", technology="solar", year=2024)["value"]
    assert data["value"].tolist() == sorted(everything, reverse=True)[:2]
    with pytest.raises(ValueError, match="single metric, technology, year and source"):
        ea.get(metric="generation", year=2024, top=2)
    with pytest.raises(ValueError, match="at least 1"):
        ea.get(metric="generation", technology="solar", year=2024, top=0)


@pytest.mark.usefixtures("ember")
def test_units_of_figures():
    assert value("emission_intensity", unit="kg/MWh") == pytest.approx(339.873, abs=0.001)
    assert value("capacity_factor", unit="%") == value("capacity_factor")


def test_servers_offer_the_figures(ember):
    options = service.list_options()
    assert "emission_intensity" in [row["figure"] for row in options["calculated_figures"]]
    answer = service.get_statistics("DEU", "emission_intensity", "total", 2024)
    assert answer["rows"][0]["value"] == pytest.approx(339.873, abs=0.001)
    assert answer["rows"][0]["status"] == "derived"
    assert "Calculated: emissions / generation" in service.get_statistics(
        "DEU", "emission_intensity", "total", 2024, format="csv"
    )


@pytest.mark.usefixtures("ember")
@pytest.mark.parametrize("figure", [*schema.figures()["figure"], "demand", "net_imports"])
def test_every_figure_has_a_chart(figure):
    image = service.get_statistics(
        ["DEU", "KEN"], figure, year=[2023, 2024], technology="total", format="chart"
    )
    assert image.startswith(b"\x89PNG")
    assert chart.default_technologies([figure])


def test_default_technologies_of_charts():
    assert chart.default_technologies("import_share") == ["total"]
    assert chart.default_technologies(["generation_share"]) == figures.MAIN_TECHNOLOGIES
    assert len(chart.default_technologies("capacity_factor")) == 7


def test_share_of_the_eu_is_weighted_and_needs_all_countries():
    # One large country with only solar, and 26 small ones with only gas.
    rows = []
    for number, code in enumerate(schema.EU27):
        size, main, other = (74.0, "renewables", "fossil") if number == 0 else (1.0, "fossil", "renewables")
        for technology, value in (("total", size), (main, size), (other, 0.0)):
            rows.append(
                (code, 2024, "generation", technology, value, "TWh", "ember", "test", "", "net", "unknown")
            )
    data = pd.DataFrame(rows, columns=schema.COLUMNS)
    none = pd.DataFrame(columns=completeness.COLUMNS)

    shares = figures.eu_shares("generation_share", data, [2024], none).set_index("technology")["value"]
    assert shares["low_carbon"] == pytest.approx(74) and shares["fossil"] == pytest.approx(26)

    assert figures.eu_shares("generation_share", data[data["country"] != "MLT"], [2024], none).empty
    gap = pd.DataFrame([("MLT", 2024, "generation", "total", ("gas",))], columns=completeness.COLUMNS)
    assert figures.eu_shares("generation_share", data, [2024], gap).empty
