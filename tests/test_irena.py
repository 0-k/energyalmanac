"""All IRENA files here are synthetic: IRENA does not allow redistribution, so the values are invented."""

import json

import pytest

import energyalmanac as ea
from energyalmanac import cache

TITLE = "Electricity capacity statistics"

CAPACITY = f"""\
Country/area,Technology,Grid connection,Year,{TITLE}
Germany,Solar photovoltaic,On-grid,2024,1000
Germany,Solar photovoltaic,Off-grid,2024,10
Germany,Solar thermal energy,On-grid,2024,2
Germany,Solar thermal energy,Off-grid,2024,..
Germany,Renewable hydropower,On-grid,2024,500
Germany,Mixed hydropower,On-grid,2024,100
Germany,Pumped hydro,On-grid,2024,300
Germany,Offshore wind energy,On-grid,2024,..
Germany,Solid biofuels,On-grid,2024,50
Congo (the),Oil,On-grid,2024,0
"""

GENERATION = """\
"Electricity generation (GWh) by Country/area, Technology, Grid connection and Year"

"Country/area","Technology","Grid connection","2023","2024"
"Germany","Solar photovoltaic","All","3000","4000"
"""


@pytest.fixture
def write(tmp_path):
    def write(text, name="irena.csv", encoding="utf-8"):
        path = tmp_path / name
        path.write_text(text, encoding=encoding)
        return path

    return write


@pytest.fixture
def irena(offline, write):
    ea.load_irena(write(CAPACITY, "capacity.csv"), write(GENERATION, "generation.csv"))
    return ea.get(source="irena").set_index(["country", "metric", "technology", "year"])


def test_values(irena):
    capacity = irena.sort_index().loc["DEU", "capacity"].droplevel("year")
    assert capacity.loc["solar_pv", ["value", "unit", "basis"]].tolist() == [1.01, "GW", "mixed"]
    assert capacity.loc["solar_csp", "value"] == 0.002  # off-grid is not reported
    assert capacity.loc["pumped_storage", "value"] == 0.3
    assert irena.loc[("COG", "capacity", "oil", 2024), "value"] == 0
    assert irena.loc[("DEU", "generation", "solar_pv", 2023), "value"] == 3


def test_missing_is_not_zero(irena):
    assert irena["value"].isna()["DEU", "capacity", "offwind", 2024]


def test_sums_are_labelled(irena):
    hydro = irena.loc[("DEU", "capacity", "hydro", 2024)]
    assert hydro["value"] == 0.6
    assert hydro["status"] == "derived"
    assert hydro["source_label"] == "Mixed hydropower + Renewable hydropower"
    assert irena.loc[("DEU", "capacity", "solar", 2024), "status"] == "derived"


def test_parts_of_bioenergy_are_not_loaded_as_bioenergy(irena):
    assert ("DEU", "capacity", "bioenergy", 2024) not in irena.index


def test_all_grids_are_not_added_to_their_parts(offline, write):
    text = CAPACITY.splitlines()[0] + "\n"
    text += "".join(
        f"Germany,Oil,{grid},2024,{v}\n" for grid, v in [("All", 5), ("On-grid", 4), ("Off-grid", 1)]
    )
    ea.load_irena(write(text))
    assert ea.get(source="irena", technology="oil")["value"].item() == 0.005


def test_data_type_column(offline, write):
    text = (
        "Country/area,Technology,Data Type,Year,Electricity statistics (MW/GWh)\n"
        "Germany,Oil,Electricity Installed Capacity (MW),2024,7\n"
        "Germany,Oil,Electricity Generation (GWh),2024,9\n"
    )
    ea.load_irena(write(text))
    data = ea.get(source="irena").set_index("metric")["value"]
    assert data.to_dict() == {"capacity": 0.007, "generation": 0.009}


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp1252"])
def test_encodings(offline, write, encoding):
    ea.load_irena(write(CAPACITY.replace("Germany", "Côte d'Ivoire"), encoding=encoding))
    assert "CIV" in set(ea.get(source="irena")["country"])


def test_unknown_areas_can_be_assigned(offline, write):
    path = write(CAPACITY.replace("Congo (the)", "Atlantis").replace("Germany", "World"))
    with pytest.raises(ea.SourceFormatError, match="Atlantis.*World"):
        ea.load_irena(path)
    assert cache.releases("irena") == []
    release = ea.load_irena(path, areas={"Atlantis": "MLT", "World": None})
    assert set(ea.get(source="irena")["country"]) == {"MLT"}

    # The choice must survive a rebuild of the cache by a newer version.
    meta = cache.cache_dir() / "irena" / release / "meta.json"
    old = json.loads(meta.read_text(encoding="utf-8")) | {"energyalmanac_version": "0"}
    meta.write_text(json.dumps(old), encoding="utf-8")
    assert set(ea.get(source="irena")["country"]) == {"MLT"}


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("Country/area", "Place", "no header"),
        ("Pumped hydro", "Fusion", "Fusion"),
        (",1000", ",1.000.000", "Unknown value"),
        (",Off-grid", ",Mini-grid", "Unknown grid"),
        (TITLE, "Electricity capacity statistics (GW)", "capacity in MW"),
        (TITLE, "Statistics", "capacity in MW"),
        ("Mixed hydropower", "Renewable hydropower", "more than one value"),
        (",2024,", ",Total,", "years"),
        ("Offshore wind energy,On-grid,2024", "Offshore wind energy,2024", "do not match"),
    ],
)
def test_unexpected_files_fail(offline, write, old, new, message):
    with pytest.raises(ea.SourceFormatError, match=message):
        ea.load_irena(write(CAPACITY.replace(old, new)))
    assert cache.releases("irena") == []


def test_only_one_grid_connection_fails(offline, write):
    lines = [line for line in CAPACITY.splitlines() if "Off-grid" not in line]
    with pytest.raises(ea.SourceFormatError, match="only has on-grid"):
        ea.load_irena(write("\n".join(lines)))


def test_never_downloads(offline):
    with pytest.raises(ValueError, match="load_irena"):
        ea.update("irena")
    with pytest.raises(ea.CacheEmptyError, match="load_irena"):
        ea.get(source="irena")
    with pytest.raises(TypeError):
        ea.load_irena()


def test_compare_shows_the_shared_origin(ember, irena):
    result = ea.compare(
        country="DEU", metric="capacity", technology="hydro", year=2024, sources=["ember", "irena"]
    )
    assert result["shared_upstream"].item() == "IRENA"


def test_all_sources_means_those_with_data(ember):
    assert set(ea.get(country="DEU", source=None)["source"]) == {"ember"}
