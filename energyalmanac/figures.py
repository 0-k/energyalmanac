"""Figures calculated from the statistics of one source, such as emissions per kWh or capacity factors.

``get`` offers them like metrics. Their rows have the status ``derived`` and their formula in place of the
source's label, so they never look like reported values. If an input is missing, the result is missing too.
"""

from typing import Optional

import numpy as np
import pandas as pd
from energyunits import Quantity

from . import completeness, schema

#: Together they are the total, without counting anything twice.
MAIN_TECHNOLOGIES = [
    "coal_total",
    "gas",
    "other_fossil",
    "nuclear",
    "hydro",
    "wind",
    "solar",
    "bioenergy",
    "other_renewables",
]

#: Largest difference between a total and the sum of its technologies, as a share. The rest is rounding.
_ROUNDING = 0.005

_INDEX = ["country", "technology", "year"]


def calculate(
    figure: str,
    data: pd.DataFrame,
    countries: Optional[list],
    years: Optional[list],
    gaps: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Rows of one figure in the schema of the statistics.

    ``data`` holds the statistics of one source, with all years and technologies of the countries.
    ``years`` are the requested years, or ``None`` for all. Growth rates need them, because they cover the
    time from the first to the last one. Values that depend on one of the incomplete totals in ``gaps`` are
    missing, and their label says so.
    """
    table = _calculate(figure, data, countries, years)
    if gaps is None or gaps.empty:
        return table
    without = data.assign(value=data["value"].mask(completeness.matches(data, gaps)))
    complete = _calculate(figure, without, countries, years)
    left_out = table["value"].notna() & complete["value"].isna()
    return complete.assign(source_label=complete["source_label"].mask(left_out, completeness.LABEL))


def eu_shares(figure: str, data: pd.DataFrame, years: Optional[list], gaps: pd.DataFrame) -> pd.DataFrame:
    """Shares of all EU countries together, with the country ``EU27``.

    ``data`` holds the statistics of one source, with all technologies. Years in which a country has no total,
    or an incomplete one, are left out, because the sum would be too small.
    """
    metric = _KINDS[figure][1]
    rows = data[(data["metric"] == metric) & data["country"].isin(schema.EU27)]
    rows = rows[rows["value"].notna() & ~completeness.matches(rows, gaps)]
    totals = rows[rows["technology"] == "total"].groupby("year")["country"].nunique()
    rows = rows[rows["year"].isin(totals.index[totals == len(schema.EU27)])]
    keys = ["year", "metric", "technology", "unit", "source", "release"]
    sums = rows.groupby(keys, as_index=False).agg(value=("value", "sum"), basis=("basis", _common))
    sums = sums.assign(country="EU27", source_label="", status="derived")
    return _calculate(figure, sums, None, years)


def _common(bases: pd.Series) -> str:
    return bases.iloc[0] if bases.nunique() == 1 else "mixed"


def contributions(data: pd.DataFrame) -> pd.DataFrame:
    """What each technology adds to the change of a total between two years.

    ``data`` holds one country, metric and source for two years, with all technologies. The result has one
    row per technology, from the largest fall to the largest rise, and the two years as columns together
    with ``change``. Fossil fuels stay together if the source does not split them.
    """
    first, last = sorted(data["year"].unique())
    table = data.pivot(index="technology", columns="year", values="value")
    totals = table.reindex(["total"]).loc["total"]
    if totals.isna().any():
        raise ValueError(f"There is no total for both {first} and {last}")
    together = ["fossil" if name == "coal_total" else name for name in MAIN_TECHNOLOGIES]
    together = [name for name in together if name not in ("gas", "other_fossil")]
    for names in (MAIN_TECHNOLOGIES, together):
        # A technology without a value counts as zero if the others already are the total.
        parts = table.reindex(names).dropna(how="all").fillna(0.0)
        if ((parts.sum() - totals).abs() <= _ROUNDING * totals.abs()).all():
            parts = parts[(parts != 0).any(axis=1)]
            return parts.assign(change=parts[last] - parts[first]).sort_values("change")
    raise ValueError(f"The technologies do not add up to the total in {first} and {last}")


def _calculate(figure: str, data: pd.DataFrame, countries, years) -> pd.DataFrame:
    inputs = _Inputs(data)
    kind, metric = _KINDS[figure]
    if kind is _growth:
        if years is None or min(years) == max(years):
            raise ValueError("Growth is an average over several years, so give the first and the last year")
        result = _growth(inputs, metric, min(years), max(years))
    elif kind is _country_share:
        result = _country_share(inputs, metric, countries)
    else:
        result = kind(inputs, metric)
    values, basis = result

    info = schema.figures().set_index("figure").loc[figure]
    label = info["formula"]
    if kind is _growth:
        label = f"average from {min(years)} to {max(years)}"
    table = pd.DataFrame({"value": values.replace([np.inf, -np.inf], np.nan), "basis": basis}).reset_index()
    table = table.assign(
        metric=figure,
        unit=info["unit"],
        source=data["source"].iloc[0] if len(data) else None,
        release=data["release"].iloc[0] if len(data) else None,
        source_label=f"Calculated: {label}",
        status="derived",
    )
    if years is not None:
        table = table[table["year"].isin(years)]
    table = table.astype({"value": float})
    return table[schema.COLUMNS].sort_values(schema.KEY, ignore_index=True)


class _Inputs:
    """Statistics as series over country, technology and year."""

    def __init__(self, data: pd.DataFrame):
        # Pumped storage is not part of the total, and its generation is net of pumping.
        self.data = data[data["technology"] != "pumped_storage"]

    def value(self, metric: str) -> pd.Series:
        return self._series(metric, "value")

    def basis(self, *metrics) -> pd.Series:
        """The common definition of all metrics, or "mixed". If one is unknown, the result is unknown."""
        first, *others = (self._series(metric, "basis") for metric in metrics)
        result = first
        for other in others:
            other = other.reindex(first.index)
            result = result.where(other.isna() | (other == result) | (result == "unknown"), "mixed")
            result = result.mask(other == "unknown", "unknown")
        return result

    def _series(self, metric: str, column: str) -> pd.Series:
        return self.data[self.data["metric"] == metric].set_index(_INDEX)[column]


def _only(values: pd.Series, level: str, wanted) -> pd.Series:
    """The rows of one technology or year, without that level. Unlike ``xs``, there may be none."""
    return values[values.index.get_level_values(level) == wanted].droplevel(level)


def _previous(values: pd.Series) -> pd.Series:
    """The value of the year before, at the same places."""
    shifted = values.copy()
    shifted.index = values.index.set_levels(values.index.levels[2] + 1, level=2)
    return shifted.reindex(values.index)


def _intensity(inputs: _Inputs, metric: str) -> tuple:
    emissions = inputs.value("emissions")
    generation = inputs.value("generation").reindex(emissions.index)
    generation = generation.where(generation > 0)
    values = Quantity(emissions.to_numpy(), "Mt") / Quantity(generation.to_numpy(), "TWh")
    return pd.Series(values.to("g/kWh").value, emissions.index), inputs.basis("emissions")


def _full_load_hours(inputs: _Inputs, metric: str) -> tuple:
    capacity = inputs.value("capacity")
    # Capacity is a year-end value, so the average of two year-ends fits the generation of the year.
    average = (capacity + _previous(capacity)) / 2
    generation = inputs.value("generation").reindex(capacity.index)
    values = Quantity(generation.to_numpy(), "TWh") / Quantity(average.where(average > 0).to_numpy(), "GW")
    hours = pd.Series(values.to("h").value, capacity.index)
    # More hours than a year has: the source's generation and capacity do not cover the same plants.
    hours = hours.where(hours <= _hours_of_year(hours))
    return hours, inputs.basis("capacity", "generation").reindex(capacity.index)


def _capacity_factor(inputs: _Inputs, metric: str) -> tuple:
    hours, basis = _full_load_hours(inputs, metric)
    return hours / _hours_of_year(hours) * 100, basis


def _hours_of_year(values: pd.Series) -> np.ndarray:
    years = values.index.get_level_values("year")
    leap = (years % 4 == 0) & ((years % 100 != 0) | (years % 400 == 0))
    return np.where(leap, 8784, 8760)


def _share(inputs: _Inputs, metric: str) -> tuple:
    values, basis = inputs.value(metric), inputs.basis(metric)
    # Renewables and nuclear together are only offered as a share. Some countries without nuclear power
    # have no row for it, so it counts as zero if the other parts already are the total.
    total, fossil, renewables, nuclear = (
        _only(values, "technology", name) for name in ("total", "fossil", "renewables", "nuclear")
    )
    low_carbon = renewables + nuclear.reindex(renewables.index).fillna(0)
    total = total.reindex(low_carbon.index)
    complete = (low_carbon + fossil.reindex(low_carbon.index) - total).abs() <= 0.01 * total
    low_carbon = low_carbon.where(complete)
    low_carbon = pd.concat({"low_carbon": low_carbon}, names=["technology"])
    values = pd.concat([values, low_carbon.reorder_levels(_INDEX)])
    totals = _only(values, "technology", "total")
    totals = totals.where(totals > 0).reindex(values.index.droplevel("technology"))
    # The total usually mixes definitions, and so does its share.
    total_basis = _only(basis, "technology", "total").reindex(totals.index)
    return values / totals.to_numpy() * 100, pd.Series(total_basis.to_numpy(), values.index)


def _change(inputs: _Inputs, metric: str) -> tuple:
    values = inputs.value(metric)
    previous = _previous(values)
    return (values / previous.where(previous > 0) - 1) * 100, inputs.basis(metric)


def _growth(inputs: _Inputs, metric: str, first: int, last: int) -> tuple:
    values, basis = inputs.value(metric), inputs.basis(metric)
    end = values[values.index.get_level_values("year") == last]
    start = _only(values, "year", first).reindex(end.index.droplevel("year")).to_numpy()
    ratio = end / np.where(start > 0, start, np.nan)
    return (ratio ** (1 / (last - first)) - 1) * 100, basis.reindex(end.index)


def _added(inputs: _Inputs, metric: str) -> tuple:
    values = inputs.value(metric)
    return values - _previous(values), inputs.basis(metric)


def _volume_effect(inputs: _Inputs, metric: str) -> tuple:
    """Change in emissions if only the generation had changed, at the average intensity of both years."""
    emissions, generation = _total(inputs, "emissions"), _total(inputs, "generation")
    intensity = emissions / generation.where(generation > 0)
    effect = (generation - _previous(generation)) * (intensity + _previous(intensity)) / 2
    return effect, inputs.basis("emissions").reindex(effect.index)


def _intensity_effect(inputs: _Inputs, metric: str) -> tuple:
    """The rest of the change: emissions per kWh, so mostly the mix of technologies."""
    emissions = _total(inputs, "emissions")
    volume, basis = _volume_effect(inputs, metric)
    return emissions - _previous(emissions) - volume, basis


def _total(inputs: _Inputs, metric: str) -> pd.Series:
    values = inputs.value(metric)
    return values[values.index.get_level_values("technology") == "total"]


def _import_share(inputs: _Inputs, metric: str) -> tuple:
    demand = inputs.value("demand")
    imports = inputs.value("net_imports").reindex(demand.index)
    return imports / demand.where(demand > 0) * 100, inputs.basis("demand")


def _country_share(inputs: _Inputs, metric: str, countries: Optional[list]) -> tuple:
    if countries is None or len(set(countries)) < 2:
        raise ValueError("Name all countries of the group, because the shares are shares of their sum")
    values = inputs.value(metric)
    groups = values.groupby(level=["technology", "year"])
    # A country without a value would make the shares of the others too large.
    complete = groups.transform("count") == len(set(countries))
    totals = groups.transform("sum")
    return values / totals.where(complete & (totals > 0)) * 100, inputs.basis(metric)


def _concentration(inputs: _Inputs, metric: str) -> tuple:
    shares, basis = _share(inputs, metric)
    main = shares[shares.index.get_level_values("technology").isin(MAIN_TECHNOLOGIES)]
    groups = (main / 100).groupby(level=["country", "year"])
    # Sources leave out technologies that a country does not have. The rest must still be complete.
    values = groups.apply(lambda parts: (parts**2).sum()).where((groups.sum() - 1).abs() < 0.01)
    values = pd.concat({"total": values}, names=["technology"]).reorder_levels(_INDEX)
    return values, basis.reindex(values.index)


_KINDS = {
    "emission_intensity": (_intensity, None),
    "capacity_factor": (_capacity_factor, None),
    "full_load_hours": (_full_load_hours, None),
    "capacity_added": (_added, "capacity"),
    "emissions_volume_effect": (_volume_effect, None),
    "emissions_intensity_effect": (_intensity_effect, None),
    "import_share": (_import_share, None),
    "generation_concentration": (_concentration, "generation"),
}
for _metric in ("capacity", "generation", "emissions"):
    _KINDS[f"{_metric}_share"] = (_share, _metric)
    _KINDS[f"{_metric}_change"] = (_change, _metric)
    _KINDS[f"{_metric}_growth"] = (_growth, _metric)
    _KINDS[f"{_metric}_country_share"] = (_country_share, _metric)
