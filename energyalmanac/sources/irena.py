"""IRENASTAT power capacity and generation, from CSV files that the user downloaded.

IRENA's terms do not allow automated access, so there is no download here and no IRENA data in this
package. The layout, labels and symbols come from published code that reads such files, see
``docs/irena.md``. They were not checked against a file from IRENA, so anything unexpected is an error.
"""

import csv
import difflib
import json
import re
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from .. import schema
from . import SourceFormatError

SOURCE = "irena"

#: Nothing is downloaded.
FILES = {}

#: Name of the file with the area names that the user assigned, next to the CSV files.
AREAS_FILE = "areas.json"

_AREA, _TECHNOLOGY, _YEAR = "country/area", "technology", "year"
_DATA_TYPE, _GRID = "data type", "grid connection"
_MISSING = {"", "..", "-", "na"}

#: Metric -> unit in the files. Some titles name it, such as "Electricity statistics (MW/GWh)".
_UNITS = {"capacity": "MW", "generation": "GWh"}


def load(directory: Path, release: str) -> pd.DataFrame:
    """Read all CSV files in ``directory`` into the energyalmanac schema."""
    raw = pd.concat([_read(path) for path in sorted(directory.glob("*.csv"))], ignore_index=True)
    _check_unique(raw, _KEYS)
    raw = _map_technologies(_map_areas(raw, directory))

    # Several labels can belong to one technology, such as hydropower with and without mixed plants.
    raw = raw.sort_values("label")
    groups = raw.groupby(["country", "year", "metric", "technology"])
    df = groups.agg(
        value=("value", lambda values: values.sum(min_count=1)),
        source_label=("label", " + ".join),
        labels=("label", "size"),
    ).reset_index()
    df["status"] = np.where(df.pop("labels") > 1, "derived", "unknown")
    for metric, unit in _UNITS.items():
        rows = df["metric"] == metric
        df.loc[rows, "value"] = schema.to_standard_unit(df.loc[rows, "value"], unit, metric)
    df["unit"] = df["metric"].map(schema.UNITS)
    df["source"] = SOURCE
    df["release"] = release
    df["basis"] = [_basis(*pair) for pair in zip(df["metric"], df["technology"])]
    df = schema.add_derived(df[schema.COLUMNS])
    return schema.validate(df.sort_values(schema.KEY, ignore_index=True))


def _read(path: Path) -> pd.DataFrame:
    """One file as a table with area, label, year, metric and value."""
    lines = _lines(path)
    start = next((i for i, line in enumerate(lines) if {_AREA, _TECHNOLOGY} <= _names(line)), None)
    if start is None:
        raise SourceFormatError(f"{path.name} has no header with the columns 'Country/area' and 'Technology'")
    header = [name.strip() for name in lines[start]]
    rows = [line for line in lines[start + 1 :] if any(cell.strip() for cell in line)]
    if any(len(row) != len(header) for row in rows):
        raise SourceFormatError(f"{path.name} has rows that do not match its header {header}")
    raw = pd.DataFrame(rows, columns=header, dtype=str).apply(lambda column: column.str.strip())

    names = {name: name.lower() for name in header}
    raw = raw.rename(columns={name: low for name, low in names.items() if low in _names(header) & _KNOWN})
    others = [name for name in raw.columns if name not in _KNOWN]
    if _YEAR not in raw:
        if not others or not all(re.fullmatch(r"\d{4}", name) for name in others):
            raise SourceFormatError(f"{path.name} needs a 'Year' column or one column per year, got {header}")
        titles = " ".join(" ".join(line) for line in lines[:start])
        raw = raw.melt([name for name in raw.columns if name in _KNOWN], var_name=_YEAR, value_name="value")
    elif len(others) == 1:
        titles = others[0]
        raw = raw.rename(columns={titles: "value"})
    else:
        raise SourceFormatError(f"{path.name} should have one column with values, but has {others}")

    kinds = raw[_DATA_TYPE] if _DATA_TYPE in raw else pd.Series(titles, index=raw.index)
    metrics = {kind: _metric(kind, path.name) for kind in kinds.unique()}
    if not raw[_YEAR].str.fullmatch(r"\d{4}").all():
        raise SourceFormatError(f"{path.name} has years that are not four digits")
    table = pd.DataFrame(
        {
            "area": raw[_AREA],
            "label": raw[_TECHNOLOGY],
            "grid": raw[_GRID].str.lower() if _GRID in raw else "all",
            "year": raw[_YEAR].astype("int64"),
            "metric": kinds.map(metrics),
            "value": [_number(value, path.name) for value in raw["value"]],
        }
    )
    return _add_up_grids(table, path.name)


_KEYS = ["area", "label", "year", "metric"]
_KNOWN = {_AREA, _TECHNOLOGY, _YEAR, _DATA_TYPE, _GRID}


def _lines(path: Path) -> list:
    content = path.read_bytes()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    return list(csv.reader(text.splitlines()))


def _names(line: list) -> set:
    return {name.strip().lower() for name in line}


def _metric(title: str, name: str) -> str:
    """The metric that a title such as "Installed electricity capacity (MW)" describes."""
    found = [metric for metric in _UNITS if metric in title.lower()]
    units = re.findall(r"\(([^)]*)\)", title)
    if len(found) != 1 or units not in ([], [_UNITS[found[0]]]):
        raise SourceFormatError(
            f"{name}: {title!r} should name either capacity in MW or generation in GWh, so it was not loaded"
        )
    return found[0]


def _number(value: str, name: str) -> float:
    if value.lower() in _MISSING:
        return np.nan
    try:
        return float(value)
    except ValueError:
        raise SourceFormatError(f"Unknown value {value!r} in {name}") from None


def _map_areas(raw: pd.DataFrame, directory: Path) -> pd.DataFrame:
    """Add the ISO code. The names that the user assigned come first."""
    countries = schema.countries()
    known = {name.lower(): code for code, name in zip(countries["country"], countries["name"])}
    known.update({row.area.lower(): row.country for row in schema.areas(SOURCE).itertuples()})
    path = directory / AREAS_FILE
    if path.exists():
        chosen = json.loads(path.read_text(encoding="utf-8"))
        known.update({area.lower(): code or "" for area, code in chosen.items()})

    names = {area: _find_area(area, known) for area in raw["area"].unique()}
    unmapped = sorted(area for area, code in names.items() if code is None)
    if unmapped:
        hints = []
        for area in unmapped:
            close = difflib.get_close_matches(area.lower(), known, n=1, cutoff=0.6)
            hints.append(f"{area!r}: {known[close[0]] or None!r}" if close else f"{area!r}: ?")
        raise SourceFormatError(
            "Unknown areas. Pass their ISO codes, or None to skip an area. The codes below are only "
            f"guesses, so check them: areas={{{', '.join(hints)}}}"
        )
    raw = raw.assign(country=raw["area"].map(names))
    return raw[raw["country"] != ""]


def _find_area(area: str, known: dict) -> Optional[str]:
    name = area.lower()
    return known.get(name, known.get(name.removesuffix("(the)").strip()))


def _map_technologies(raw: pd.DataFrame) -> pd.DataFrame:
    mapping = schema.mapping(SOURCE)
    codes = {label.lower(): code for label, code in zip(mapping["source_label"], mapping["code"])}
    unmapped = sorted(label for label in raw["label"].unique() if label.lower() not in codes)
    if unmapped:
        raise SourceFormatError(f"IRENA technologies that are missing in mapping_irena.csv: {unmapped}")
    raw = raw.assign(technology=raw["label"].str.lower().map(codes))
    return raw[raw["technology"] != ""]


def _add_up_grids(table: pd.DataFrame, name: str) -> pd.DataFrame:
    """One row per value: the one for all grids if the file has it, otherwise on-grid plus off-grid."""
    unknown = {grid for grid in table["grid"].unique() if not grid.startswith("all")} - {
        "on-grid",
        "off-grid",
    }
    if unknown:
        raise SourceFormatError(f"Unknown grid connections in {name}: {sorted(unknown)}")
    _check_unique(table, [*_KEYS, "grid"])
    everything = table["grid"].str.startswith("all")
    if everything.any():
        return table[everything].drop(columns="grid")
    if table["grid"].nunique() == 1:
        raise SourceFormatError(
            f"{name} only has {table['grid'].iloc[0]} plants. Export all grid connections, because the "
            "values would otherwise be too small."
        )
    # Off-grid plants are often not reported, which leaves the on-grid value.
    return table.groupby(_KEYS, as_index=False)["value"].sum(min_count=1)


def _check_unique(table: pd.DataFrame, keys: list) -> None:
    duplicates = table[table.duplicated(keys)]
    if len(duplicates):
        raise SourceFormatError(f"There is more than one value for {duplicates[keys].iloc[0].to_dict()}")


def _basis(metric: str, technology: str) -> str:
    if metric == "generation":
        return "unknown"
    # IRENA asks countries for net capacity, and for solar in AC, but not all of them follow.
    return "mixed" if technology in {"solar", "solar_pv", "renewables"} else "net"
