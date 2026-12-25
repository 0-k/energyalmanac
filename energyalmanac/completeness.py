"""Totals that rest on incomplete fuel data.

Ember's total for Germany from 1985 to 1989 is only gas, and before 2000 EIA has wind, solar and bioenergy
capacity only for the United States. Such totals look normal, so they are detected here. Nothing calculated is
based on them, and callers get the reason.
"""

import pandas as pd

from . import schema

#: Smaller gaps do not matter: sources differ by more.
MIN_MISSING_SHARE = 0.02

#: A technology is a common gap in years in which fewer of the countries have a value.
MIN_COUNTRY_SHARE = 0.1

#: In place of the formula or the sum, so that every format has the reason in the row itself.
LABEL = "Not calculated: incomplete fuel data"

COLUMNS = ["country", "year", "metric", "technology", "missing"]

_AGGREGATES = ["fossil", "renewables", "total"]  # parts first
_KEY = COLUMNS[:4]


def find(data: pd.DataFrame) -> pd.DataFrame:
    """Incomplete aggregates of one source, with the technologies that are ``missing``.

    ``data`` holds all countries, because a gap can be common to most of them. A technology without a value is
    only a gap if there is evidence for that, because many are missing until a country's first plant:

    - it had a value above zero in an earlier year,
    - hardly any country has a value in that year, but this one has later, or
    - several technologies of the country start in the same later year.

    Aggregates that are larger than the sum of their known parts are not affected, such as EIA's fossil
    generation before 2000, which is only not split by fuel.
    """
    found = []
    for metric in ("capacity", "generation", "emissions"):
        rows = data[data["metric"] == metric]
        known = rows[rows["value"].notna()]
        coverage = known.groupby(["year", "technology"])["country"].size().unstack(fill_value=0)
        coverage = coverage.div(known.groupby("year")["country"].nunique(), axis=0)
        if len(rows):
            found.extend(_find(rows, metric, coverage))
    if not found:
        return pd.DataFrame(columns=COLUMNS)
    result = pd.concat(found, ignore_index=True)
    # Demand is generation plus net imports, so it has the same gaps.
    demand = result[(result["metric"] == "generation") & (result["technology"] == "total")]
    return pd.concat([result, demand.assign(metric="demand")], ignore_index=True)


def _find(rows: pd.DataFrame, metric: str, coverage: pd.DataFrame):
    values = rows.pivot(index=["country", "year"], columns="technology", values="value")
    years = values.index.get_level_values("year")
    tree = schema.technologies()
    parts = {
        name: [code for code in tree.loc[tree["parent"] == name, "code"] if code in values]
        for name in _AGGREGATES
        if name in values
    }
    gap = values.isna()
    by_country = values.groupby(level="country")
    later = by_country.bfill()
    expected = by_country.ffill()
    expected = expected.where(expected > 0)
    for code in values:
        if code in coverage:
            rare = coverage[code].reindex(years).to_numpy() < MIN_COUNTRY_SHARE
            expected[code] = expected[code].fillna(later[code].where(rare))

    # The year in which each technology starts, if it is a relevant part of the total then.
    leaves = [code for names in parts.values() for code in names if code not in parts]
    if "total" in values:
        starts = pd.DataFrame({code: pd.Series(years, values.index).where(~gap[code]) for code in leaves})
        starts = starts.groupby(level="country").bfill()
        relevant = later[leaves].gt(MIN_MISSING_SHARE * later["total"], axis=0)
        starts = starts.where(gap[leaves] & relevant)
        together = starts.eq(starts.min(axis=1), axis=0).sum(axis=1) > 1
        expected = expected.where(expected.notna() | ~gap, later.where(together, axis=0))

    lost = {}
    for name, codes in parts.items():
        # The loss of each part: all of it, or what is missing inside it.
        loss = pd.DataFrame(0.0, values.index, codes)
        for code in codes:
            inner = lost[code].sum(axis=1) if code in lost else 0.0
            loss[code] = expected[code].where(gap[code], inner).fillna(0.0)
        covered = (values[codes].sum(axis=1) - values[name]).abs() > 0.01 * values[name].abs()
        loss[covered | gap[name]] = 0.0
        lost[name] = loss
        missing = loss.sum(axis=1)
        hits = missing[missing > MIN_MISSING_SHARE * (values[name] + missing)].index
        yield pd.DataFrame(
            [
                (country, year, metric, name, _names(codes, gap.loc[(country, year)], parts, expected))
                for country, year in hits
            ],
            columns=COLUMNS,
        )


def _names(codes: list, gap: pd.Series, parts: dict, expected: pd.DataFrame) -> tuple:
    """The most detailed missing technologies that the country has at another time."""
    names = []
    for code in codes:
        if code in parts:
            names.extend(_names(parts[code], gap, parts, expected))
        elif gap[code] and expected.at[gap.name, code] > 0:
            names.append(code)
    return tuple(names)


def matches(data: pd.DataFrame, incomplete: pd.DataFrame) -> pd.Series:
    """Which rows of ``data`` are incomplete aggregates."""
    keys = pd.MultiIndex.from_frame(incomplete[_KEY])
    return pd.Series(pd.MultiIndex.from_frame(data[_KEY]).isin(keys), data.index)


def describe(incomplete: pd.DataFrame, names: bool = True) -> str:
    """Countries and years, at most three, by default with the ``names`` of the missing technologies."""
    countries = incomplete.groupby("country", sort=False)
    texts = []
    for country, rows in list(countries)[:3]:
        text = f"{country} {_periods(sorted(set(rows['year'])))}"
        if names:
            text += f" ({', '.join(sorted(set().union(*rows['missing'])))})"
        texts.append(text)
    more = len(countries) - len(texts)
    if more > 0:
        texts.append(f"{more} more {'country' if more == 1 else 'countries'}")
    return "; ".join(texts)


def _periods(years: list) -> str:
    """Sorted years as text, such as "1985 to 1989, 2023"."""
    starts = [year for year in years if year - 1 not in years]
    ends = [year for year in years if year + 1 not in years]
    return ", ".join(str(a) if a == b else f"{a} to {b}" for a, b in zip(starts, ends))
