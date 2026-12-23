"""Ember yearly electricity data: two CSV files, one global and one for Europe.

The global file is the base. The European file only adds hard coal, lignite, onshore wind and
offshore wind, and has no capacity column. ``data/mapping_ember.csv`` holds both decisions.
"""

from pathlib import Path

import pandas as pd

from .. import schema
from . import SourceFormatError

SOURCE = "ember"

_BASE_URL = "https://files.ember-energy.org/public-downloads/generation/outputs/"

#: Local file name -> URL. ``update`` downloads exactly these files.
FILES = {
    "release_generation_yearly_global.csv": _BASE_URL + "release_generation_yearly_global.csv",
    "release_generation_yearly_lower.csv": _BASE_URL + "release_generation_yearly_lower.csv",
}

_GLOBAL_HEADER = [
    "Area",
    "ISO 3 code",
    "Year",
    "Area type",
    "Electricity source",
    "Is aggregated source",
    "Generation (TWh)",
    "Generation YoY change (TWh)",
    "Generation YoY change (%)",
    "Share of generation (%)",
    "Share of generation YoY change (% points)",
    "Capacity (GW)",
    "Emissions (MtCO2e)",
    "Emissions YoY change (MtCO2e)",
    "Emissions YoY change (%)",
    "Share of emissions (%)",
    "Emissions intensity (gCO2e/kWh)",
    "Continent",
    "Ember region",
    "EU member",
    "OECD member",
    "G20 member",
    "G7 member",
    "ASEAN member",
]
_EUROPE_HEADER = [column for column in _GLOBAL_HEADER if column != "Capacity (GW)"]

#: Metric -> (Ember column, its unit). "Mt" carries no CO2e meaning; the basis column does.
_METRICS = {
    "capacity": ("Capacity (GW)", "GW"),
    "generation": ("Generation (TWh)", "TWh"),
    "emissions": ("Emissions (MtCO2e)", "Mt"),
}

#: Labels in the global file that are no technology -> metric. Their values are in the generation column.
_BALANCE = {"Demand": "demand", "Net imports": "net_imports"}

_COUNTRY = "Country or economy"
_REGION = "Region"

# Non-fossil capacity comes from IRENA (net). Everything else is a mix of gross and net sources,
# or for solar of AC and DC.
_NET_CAPACITY = {
    "nuclear",
    "hydro",
    "wind",
    "bioenergy",
    "other_renewables",
}


def load(directory: Path, release: str) -> pd.DataFrame:
    """Read both downloaded files from ``directory`` into the energyalmanac schema."""
    tables = [
        _load_file(directory / "release_generation_yearly_global.csv", "global", _GLOBAL_HEADER, release),
        _load_file(directory / "release_generation_yearly_lower.csv", "europe", _EUROPE_HEADER, release),
    ]
    df = pd.concat(tables, ignore_index=True)
    df = df.sort_values(schema.KEY, ignore_index=True)
    return schema.validate(df)


def _load_file(path: Path, file: str, header: list, release: str) -> pd.DataFrame:
    # Only empty cells are missing values.
    raw = pd.read_csv(path, keep_default_na=False, na_values=[""], encoding="utf-8")
    _check_header(list(raw.columns), header, path.name)
    raw = _select_countries(raw, path.name)
    raw["technology"] = _map_labels(raw["Electricity source"], file, path.name)

    tables = []
    if file == "global":
        for label, metric in _BALANCE.items():
            rows = raw[raw["Electricity source"] == label].assign(technology="total")
            tables.append(_table(rows, metric, *_METRICS["generation"], release))
    raw = raw[raw["technology"] != ""]
    for metric, (column, unit) in _METRICS.items():
        if column in raw:
            tables.append(_table(raw, metric, column, unit, release))
    return pd.concat(tables, ignore_index=True)


def _table(raw: pd.DataFrame, metric: str, column: str, unit: str, release: str) -> pd.DataFrame:
    table = pd.DataFrame(
        {
            "country": raw["ISO 3 code"],
            "year": raw["Year"].astype("int64"),
            "metric": metric,
            "technology": raw["technology"],
            "value": schema.to_standard_unit(raw[column], unit, metric),
            "unit": schema.UNITS[metric],
            "source": SOURCE,
            "release": release,
            "source_label": raw["Electricity source"],
            "basis": [_basis(metric, technology) for technology in raw["technology"]],
            # The files do not say which values are estimated or preliminary.
            "status": "unknown",
        }
    )
    return table[schema.COLUMNS]


def _check_header(actual: list, expected: list, name: str) -> None:
    if actual == expected:
        return
    raise SourceFormatError(
        f"The columns of {name} have changed, so it was not loaded. "
        f"Missing: {[c for c in expected if c not in actual]}. "
        f"New: {[c for c in actual if c not in expected]}. "
        "If both lists are empty, only the order changed. energyalmanac needs an update."
    )


def _select_countries(raw: pd.DataFrame, name: str) -> pd.DataFrame:
    """Drop world and regional aggregates and check that every country is known."""
    unknown_types = set(raw["Area type"].dropna().unique()) - {_COUNTRY, _REGION}
    if unknown_types or raw["Area type"].isna().any():
        raise SourceFormatError(f"Unknown 'Area type' in {name}: {sorted(unknown_types) or 'missing value'}")
    raw = raw[raw["Area type"] == _COUNTRY].copy()
    unmapped = raw.loc[~raw["ISO 3 code"].isin(schema.countries()["country"]), ["Area", "ISO 3 code"]]
    if len(unmapped):
        pairs = unmapped.drop_duplicates().to_records(index=False).tolist()
        raise SourceFormatError(f"Countries in {name} that are missing in countries.csv: {pairs}")
    return raw


def _map_labels(labels: pd.Series, file: str, name: str) -> pd.Series:
    mapping = schema.mapping(SOURCE)
    mapping = mapping[mapping["file"] == file].set_index("source_label")["code"]
    unmapped = sorted(set(labels.fillna("")) - set(mapping.index))
    if unmapped:
        raise SourceFormatError(f"Labels in {name} that are missing in mapping_ember.csv: {unmapped}")
    return labels.map(mapping)


def _basis(metric: str, technology: str) -> str:
    if metric == "emissions":
        return "lifecycle_co2e"
    if metric == "net_imports":
        return "unknown"
    if metric == "capacity" and technology in _NET_CAPACITY:
        return "net"
    # Ember aims for gross generation, but its US figures match EIA's net generation.
    return "mixed"
