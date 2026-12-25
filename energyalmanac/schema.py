"""Columns, allowed values and validation of the statistics table."""

from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
from energyunits import Quantity

from ._version import __version__

#: How to cite this package. The data has its own attribution, see :func:`source_info`.
CITATION = f"energyalmanac {__version__}, https://github.com/0-k/energyalmanac"

#: Members of the European Union since 2020.
EU27 = tuple(
    "AUT BEL BGR CYP CZE DEU DNK ESP EST FIN FRA GRC HRV HUN IRL ITA LTU LUX LVA MLT NLD POL PRT ROU SVK SVN "
    "SWE".split()
)

DATA_DIR = Path(__file__).parent / "data"

#: Demand and net imports only have the technology "total".
UNITS = {"capacity": "GW", "generation": "TWh", "emissions": "Mt", "demand": "TWh", "net_imports": "TWh"}

BASES = {
    "capacity": {"ac", "dc", "mixed", "net", "gross", "unknown"},
    "generation": {"gross", "net", "mixed", "unknown"},
    "emissions": {"combustion_co2", "lifecycle_co2e", "unknown"},
    "demand": {"gross", "net", "mixed", "unknown"},
    "net_imports": {"unknown"},
}

# "derived" marks sums that energyalmanac calculated because the source does not report them.
STATUSES = {"reported", "estimated", "preliminary", "derived", "unknown"}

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


def read_data(name: str) -> pd.DataFrame:
    """A copy of a table of the package, with all values as text."""
    return _read_data(name).copy()


def lcoe_source() -> pd.DataFrame:
    """Licence, attribution and links of the report with the LCOE. It is not a source of statistics."""
    return read_data("lcoe_source.csv")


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


def areas(source: str) -> pd.DataFrame:
    """Area codes of a source that differ from ISO 3166-1. An empty country means excluded."""
    return _read_data(f"areas_{source}.csv").copy()


def upstream(source: str) -> pd.DataFrame:
    """Where a source takes its values from, by country, metric, technology and years."""
    return _read_data(f"upstream_{source}.csv").copy()


def reasons() -> pd.DataFrame:
    """Reason codes of ``compare`` with their explanation."""
    return _read_data("reasons.csv").copy()


def figures() -> pd.DataFrame:
    """Figures that energyalmanac calculates, with the technologies that a chart shows by default."""
    return _read_data("figures.csv").copy()


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    """Add aggregates that the source does not report, as the sum of their complete parts.

    An aggregate is only added to a metric for which the source reports all its parts and never the
    aggregate itself. The sum is null if a part is null. Derived rows have the status "derived".
    """
    tree = technologies()
    children = tree[tree["parent"] != ""].groupby("parent")["code"].agg(list)
    for metric in df["metric"].unique():
        # Backwards through the tree, so that parts are derived before the aggregates they belong to.
        for parent in reversed(tree["code"].tolist()):
            rows = df[df["metric"] == metric]
            reported = set(rows["technology"])
            if parent not in children or parent in reported or not set(children[parent]) <= reported:
                continue
            parts = rows[rows["technology"].isin(children[parent])]
            groups = parts.groupby(["country", "year"])
            derived = groups["value"].agg(["sum", "count", "size"])
            derived["value"] = derived["sum"].where(derived["count"] == len(children[parent]))
            derived["basis"] = groups["basis"].first().where(groups["basis"].nunique() == 1, "mixed")
            derived = derived[derived["size"] == len(children[parent])].reset_index()
            derived = derived.assign(
                metric=metric,
                technology=parent,
                unit=UNITS[metric],
                source=rows["source"].iloc[0],
                release=rows["release"].iloc[0],
                source_label="Sum of " + ", ".join(children[parent]),
                status="derived",
            )
            df = pd.concat([df, derived[COLUMNS]], ignore_index=True)
    return df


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
