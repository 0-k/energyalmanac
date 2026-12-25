"""Plausibility checks. They flag values and never change or remove them."""

import tomllib
from functools import cache
from typing import Optional

import numpy as np
import pandas as pd

from . import query, schema

HOURS_PER_YEAR = 8760

COLUMNS = [
    "country",
    "year",
    "technology",
    "metric",
    "check",
    "severity",
    "value",
    "message",
    "source",
    "release",
]

SEVERITIES = ["error", "warning", "info"]


@cache
def thresholds() -> dict:
    """Thresholds from ``data/thresholds.toml``."""
    with open(schema.DATA_DIR / "thresholds.toml", "rb") as file:
        return tomllib.load(file)


def check(country=None, year=None, source: str = "ember", release: Optional[str] = None) -> pd.DataFrame:
    """Implausible values as a table with one row per finding, most severe first.

    Args:
        country: ISO 3166-1 alpha-3 code(s). ``None`` means all.
        year: Year(s). ``None`` means all.
        source: Source name.
        release: Cached release of the source. The default is the latest.

    A finding is a reason to look closer, not proof of an error. ``value`` is the number that was
    checked, and ``message`` explains it. An empty table means that nothing was found.
    """
    if not isinstance(source, str):
        raise TypeError(f"check needs one source, got {source!r}")
    selected = query.lookup(country=country, year=year, source=source, release=release)
    # The checks need other years and countries for context, so they run on everything.
    findings = run(query.lookup(source=source, release=release))
    wanted = findings["country"].isin(selected["country"]) & findings["year"].isin(selected["year"])
    return findings[wanted].reset_index(drop=True)


def run(data: pd.DataFrame) -> pd.DataFrame:
    """Run every check on a table that holds one release of one source."""
    fleets = _fleets(data)
    findings = pd.concat(
        [
            _negative_values(data),
            _capacity_factor(fleets),
            _typical_capacity_factor(fleets),
            _missing_capacity(fleets),
            _sum_of_parts(data),
            _capacity_fall(fleets),
        ],
        ignore_index=True,
    )
    if len(data):
        findings["source"] = data["source"].iloc[0]
        findings["release"] = data["release"].iloc[0]
    findings = findings.reindex(columns=COLUMNS).astype({"year": "int64", "value": float})
    order = findings["severity"].map(SEVERITIES.index)
    keys = ["order", "country", "year", "technology", "check"]
    return findings.assign(order=order).sort_values(keys, ignore_index=True)[COLUMNS]


def _finding(rows: pd.DataFrame, name: str, severity: str, metric, value, message) -> pd.DataFrame:
    """Findings for ``rows``, which need the columns country, year and technology."""
    findings = rows[["country", "year", "technology"]].copy()
    findings["metric"] = metric
    findings["check"] = name
    findings["severity"] = severity
    findings["value"] = value
    findings["message"] = message
    return findings


def _fleets(data: pd.DataFrame) -> pd.DataFrame:
    """Capacity and generation side by side, with the previous year-end and the average capacity.

    Only the most detailed technologies with capacity are kept, so that one problem is not reported
    again for every aggregate above it.
    """
    parents = schema.technologies().set_index("code")["parent"]
    reported = set(data.loc[data["metric"] == "capacity", "technology"])
    detailed = reported - {parents[technology] for technology in reported}

    keys = ["country", "technology", "year"]
    capacity = data[(data["metric"] == "capacity") & data["technology"].isin(detailed)]
    fleets = capacity[[*keys, "value"]].rename(columns={"value": "capacity"})
    generation = data[data["metric"] == "generation"]
    generation = generation[[*keys, "value"]].rename(columns={"value": "generation"})
    totals = generation[generation["technology"] == "total"].drop(columns="technology")
    totals = totals.rename(columns={"generation": "total_generation"})
    previous = fleets.rename(columns={"capacity": "previous"}).assign(year=lambda rows: rows["year"] + 1)

    fleets = fleets.merge(generation, on=keys, how="left").merge(previous, on=keys, how="left")
    fleets = fleets.merge(totals, on=["country", "year"], how="left")
    # Capacity is a year-end value. Averaging avoids odd results for fast-growing technologies.
    average = (fleets["capacity"] + fleets["previous"]) / 2
    fleets["average"] = average.fillna(fleets["capacity"])
    running = fleets["average"] > 0
    fleets["factor"] = np.nan
    fleets.loc[running, "factor"] = (
        fleets["generation"][running] * 1000 / (fleets["average"][running] * HOURS_PER_YEAR)
    )
    return fleets


def _negative_values(data: pd.DataFrame) -> pd.DataFrame:
    # Pumped-storage generation is net of pumping.
    allowed = (data["technology"] == "pumped_storage") & (data["metric"] == "generation")
    allowed |= data["metric"] == "net_imports"
    rows = data[(data["value"] < 0) & ~allowed]
    message = [
        f"{metric} is negative: {value:g} {unit}"
        for metric, value, unit in _tuples(rows, "metric value unit")
    ]
    return _finding(rows, "negative_value", "error", rows["metric"], rows["value"], message)


def _tuples(rows: pd.DataFrame, columns: str):
    return rows[columns.split()].itertuples(index=False, name=None)


def _factor_message(rows: pd.DataFrame, reasons) -> list:
    return [
        f"Capacity factor {factor:.2f} is {reason}: {generation:g} TWh from {average:g} GW"
        for (factor, generation, average), reason in zip(_tuples(rows, "factor generation average"), reasons)
    ]


def _capacity_factor(fleets: pd.DataFrame) -> pd.DataFrame:
    limits = thresholds()["capacity_factor"]
    large = fleets["average"] >= limits["min_capacity_GW"]
    rows = fleets[large & (fleets["factor"] > limits["maximum"])]
    message = _factor_message(rows, [f"above {limits['maximum']:g}"] * len(rows))
    return _finding(rows, "capacity_factor", "warning", "generation", rows["factor"], message)


def _typical_capacity_factor(fleets: pd.DataFrame) -> pd.DataFrame:
    limits = thresholds()["capacity_factor"]
    typical = limits["typical"]
    low = fleets["technology"].map({code: limit.get("min") for code, limit in typical.items()}).astype(float)
    high = fleets["technology"].map({code: limit.get("max") for code, limit in typical.items()}).astype(float)
    # Values above the maximum are already reported by the capacity_factor check.
    candidates = (fleets["average"] >= limits["min_capacity_GW"]) & (fleets["factor"] <= limits["maximum"])
    tables = []
    for outside, limit, side in (
        (fleets["factor"] < low, low, "below"),
        (fleets["factor"] > high, high, "above"),
    ):
        rows = fleets[candidates & outside]
        reasons = [f"{side} the typical {value:g}" for value in limit[rows.index]]
        message = _factor_message(rows, reasons)
        tables.append(
            _finding(rows, "typical_capacity_factor", "warning", "generation", rows["factor"], message)
        )
    return pd.concat(tables)


def _missing_capacity(fleets: pd.DataFrame) -> pd.DataFrame:
    limits = thresholds()["missing_capacity"]
    # Years without any capacity, such as those before 2000 in Ember, are a gap in the source.
    covered = set(fleets.loc[fleets["capacity"].notna(), "year"])
    # A plant that closed during the year still has an average above zero.
    missing = fleets["average"].isna() | (fleets["average"] == 0)
    share = fleets["generation"] / fleets["total_generation"]
    relevant = (fleets["generation"] > limits["min_generation_TWh"]) & (share > limits["min_share_of_total"])
    rows = fleets[missing & relevant & fleets["year"].isin(covered)]
    message = [
        f"Capacity is {'missing' if np.isnan(capacity) else 'zero'}, but generation is {generation:g} TWh"
        for capacity, generation in _tuples(rows, "capacity generation")
    ]
    return _finding(rows, "missing_capacity", "warning", "capacity", rows["capacity"], message)


def _sum_of_parts(data: pd.DataFrame) -> pd.DataFrame:
    limits = thresholds()["sum_of_parts"]
    tree = schema.technologies()
    tables = []
    for metric, rows in data.groupby("metric"):
        wide = rows.pivot(index=["country", "year"], columns="technology", values="value")
        for parent, children in tree[tree["parent"] != ""].groupby("parent")["code"]:
            # Only complete sets can be compared.
            if parent not in wide or not set(children) <= set(wide.columns):
                continue
            complete = wide[[parent, *children]].dropna()
            parts, whole = complete[list(children)].sum(axis=1), complete[parent]
            difference = (parts - whole).abs()
            wrong = (difference > limits["relative"] * whole.abs()) & (difference > limits["absolute"])
            found = pd.DataFrame({"parts": parts, "whole": whole, "difference": parts - whole})[wrong]
            found = found.reset_index().assign(technology=parent)
            message = [
                f"The parts of {parent} add up to {a:g} {schema.UNITS[metric]}, but {b:g} is reported"
                for a, b in _tuples(found, "parts whole")
            ]
            tables.append(_finding(found, "sum_of_parts", "warning", metric, found["difference"], message))
    return pd.concat(tables) if tables else pd.DataFrame()


def _capacity_fall(fleets: pd.DataFrame) -> pd.DataFrame:
    limits = thresholds()["capacity_fall"]
    fall = fleets["previous"] - fleets["capacity"]
    large = (fall > limits["relative"] * fleets["previous"]) & (fall > limits["min_fall_GW"])
    rows = fleets[large]
    message = [
        f"Capacity fell by {1 - capacity / previous:.0%} in one year: from {previous:g} to {capacity:g} GW"
        for capacity, previous in _tuples(rows, "capacity previous")
    ]
    return _finding(rows, "capacity_fall", "info", "capacity", -fall[large], message)
