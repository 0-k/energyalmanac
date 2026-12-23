"""EIA international electricity data from the bulk file, which needs no API key.

The file has one JSON object per line. Electricity series are named
``INTL.{product}-{activity}-{area}-{unit}.A``, for example ``INTL.116-7-DEU-MK.A``.
"""

import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .. import schema
from . import SourceFormatError

SOURCE = "eia"

#: Local file name -> URL. ``update`` downloads exactly this file.
FILES = {"INTL.zip": "https://www.eia.gov/opendata/bulk/INTL.zip"}

_MEMBER = "INTL.txt"

#: Activity and unit in the series ID -> (metric, unit name in the file, the same unit in energyunits).
_SERIES = {
    ("7", "MK"): ("capacity", "million kilowatts", "GW"),
    ("12", "BKWH"): ("generation", "billion kilowatthours", "TWh"),
}
_SERIES_ID = re.compile(rb'"series_id":"INTL\.(\d+)-(7|12)-([^-"]+)-(MK|BKWH)\.A"')

#: Generation is named "net generation". The file does not say whether capacity is net or gross.
_BASIS = {"capacity": "unknown", "generation": "net"}

#: Not available, not applicable, and included elsewhere. EIA's documentation page does not define them.
_MISSING = {"NA", "--", "ie"}


def load(directory: Path, release: str) -> pd.DataFrame:
    """Read the downloaded bulk file from ``directory`` into the energyalmanac schema."""
    mapping = schema.mapping(SOURCE).set_index("product")
    # EIA area -> ISO code. An empty code means deliberately excluded.
    countries = {code: code for code in schema.countries()["country"]}
    countries.update(schema.areas(SOURCE).set_index("area")["country"])
    columns = {
        name: [] for name in ("country", "year", "metric", "technology", "value", "unit", "source_label")
    }
    products = set()
    for product, activity, area, unit, series in _read_series(directory / "INTL.zip"):
        metric, unit_name, _ = _SERIES[activity, unit]
        if product not in mapping.index:
            raise SourceFormatError(f"EIA product {product} ({series['name']}) is missing in mapping_eia.csv")
        label, code = mapping.loc[product, ["source_label", "code"]]
        if not series["name"].startswith(label) or series["units"] != unit_name:
            raise SourceFormatError(
                f"EIA product {product} was {label!r} in {unit_name}, but is now "
                f"{series['name']!r} in {series['units']}. energyalmanac needs an update."
            )
        products.add(product)
        if area not in countries:
            raise SourceFormatError(f"EIA area {area!r} is neither in countries.csv nor in areas_eia.csv")
        country = countries[area]
        if code == "" or country == "":
            continue
        for year, value in series["data"]:
            columns["country"].append(country)
            columns["year"].append(int(year))
            columns["metric"].append(metric)
            columns["technology"].append(code)
            columns["value"].append(_number(value, series["series_id"]))
            columns["unit"].append(schema.UNITS[metric])
            columns["source_label"].append(label)
    missing = sorted(set(mapping.index) - products, key=int)
    if missing:
        raise SourceFormatError(f"EIA products that are no longer in the file: {missing}")

    df = pd.DataFrame(columns).astype({"value": float})
    for metric, _, unit in _SERIES.values():
        rows = df["metric"] == metric
        df.loc[rows, "value"] = schema.to_standard_unit(df.loc[rows, "value"], unit, metric)
    df["source"] = SOURCE
    df["release"] = release
    df["basis"] = df["metric"].map(_BASIS)
    # The file does not say which values are estimated or preliminary.
    df["status"] = "unknown"
    df = schema.add_derived(df[schema.COLUMNS])
    return schema.validate(df.sort_values(schema.KEY, ignore_index=True))


def _read_series(path: Path):
    """Yield product, activity, area, unit and the JSON object of every electricity series."""
    with zipfile.ZipFile(path) as archive:
        if _MEMBER not in archive.namelist():
            raise SourceFormatError(f"{path.name} has no {_MEMBER}, only {archive.namelist()}")
        with archive.open(_MEMBER) as lines:
            for line in lines:
                match = _SERIES_ID.search(line)
                if match:
                    product, activity, area, unit = (group.decode() for group in match.groups())
                    if (activity, unit) in _SERIES:
                        yield product, activity, area, unit, json.loads(line)


def _number(value, series_id: str) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if value in _MISSING:
        return np.nan
    raise SourceFormatError(f"Unknown value {value!r} in EIA series {series_id}")
