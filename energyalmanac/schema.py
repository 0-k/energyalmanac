"""Columns, allowed values and validation of the statistics table."""

from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
from energyunits import Quantity

DATA_DIR = Path(__file__).parent / "data"

UNITS = {"capacity": "GW", "generation": "TWh", "emissions": "Mt"}

BASES = {
    "capacity": {"ac", "dc", "mixed", "net", "gross", "unknown"},
    "generation": {"gross", "net", "mixed", "unknown"},
    "emissions": {"combustion_co2", "lifecycle_co2e", "unknown"},
}

STATUSES = {"reported", "estimated", "preliminary", "unknown"}

COLUMNS = [
    "country",
    "year",
    "metric",
    "technology",
    "value",
    "unit",
    "source",
    "release",
    "source_label",
    "basis",
    "status",
]

KEY = ["country", "year", "metric", "technology", "source", "release", "basis"]


class SchemaError(ValueError):
    """A table does not follow the energyalmanac schema."""


@cache
def _read_data(name: str) -> pd.DataFrame:
    # Empty cells stay empty strings, and "NA" would be a valid code.
    return pd.read_csv(DATA_DIR / name, dtype=str, keep_default_na=False)


def countries() -> pd.DataFrame:
    """Known countries: ISO 3166-1 alpha-3 code and name."""
    return _read_data("countries.csv").copy()


def technologies() -> pd.DataFrame:
    """Technology tree: code, parent, label, PyPSA carrier and note."""
    return _read_data("technologies.csv").copy()


def source_info() -> pd.DataFrame:
    """Licence, attribution and links of every supported source."""
    return _read_data("sources.csv").copy()


def mapping(source: str) -> pd.DataFrame:
    """Technology mapping of a source. An empty code means deliberately excluded."""
    return _read_data(f"mapping_{source}.csv").copy()


def to_standard_unit(values, unit: str, metric: str) -> np.ndarray:
    """Convert a whole column from ``unit`` to the standard unit of ``metric``."""
    return Quantity(values, unit).to(UNITS[metric]).value


def _check_allowed(values: pd.Series, allowed, what: str) -> None:
    unknown = sorted(set(values.dropna().unique()) - set(allowed))
    if unknown or values.isna().any():
        raise SchemaError(f"Invalid {what}: {unknown or 'missing value'}")


def validate(df: pd.DataFrame) -> pd.DataFrame:
    """Return ``df`` unchanged if it follows the schema, otherwise raise :class:`SchemaError`."""
    if list(df.columns) != COLUMNS:
        raise SchemaError(f"Expected the columns {COLUMNS}, got {list(df.columns)}")
    if not pd.api.types.is_integer_dtype(df["year"]):
        raise SchemaError(f"Column 'year' must be an integer, got {df['year'].dtype}")
    if not pd.api.types.is_float_dtype(df["value"]):
        raise SchemaError(f"Column 'value' must be a float, got {df['value'].dtype}")
    if np.isinf(df["value"]).any():
        raise SchemaError("Column 'value' contains infinite numbers")

    _check_allowed(df["country"], countries()["country"], "country")
    _check_allowed(df["metric"], UNITS, "metric")
    _check_allowed(df["technology"], technologies()["code"], "technology")
    _check_allowed(df["source"], source_info()["source"], "source")
    _check_allowed(df["status"], STATUSES, "status")
    for metric, rows in df.groupby("metric"):
        _check_allowed(rows["unit"], {UNITS[metric]}, f"unit for {metric}")
        _check_allowed(rows["basis"], BASES[metric], f"basis for {metric}")
    for column in ("release", "source_label"):
        if df[column].isna().any() or (df[column] == "").any():
            raise SchemaError(f"Column '{column}' has missing values")

    duplicates = df[df.duplicated(KEY, keep=False)]
    if len(duplicates):
        raise SchemaError(f"{len(duplicates)} rows share a key, for example:\n{duplicates[KEY].head()}")
    return df
