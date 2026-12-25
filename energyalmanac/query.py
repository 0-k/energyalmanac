"""Public functions to look up statistics and their sources."""

import difflib
import warnings
from collections.abc import Iterable
from typing import Optional

import pandas as pd
from energyunits import EnergyUnitsError, Quantity

from . import cache, completeness, figures, schema


def as_list(value) -> list:
    if isinstance(value, Iterable) and not isinstance(value, str):
        return list(value)
    return [value]


def check_known(values: list, known: dict, what: str) -> None:
    """Raise if a value is not a key of ``known``, a dict of code -> name."""
    for value in values:
        if value in known:
            continue
        if what == "country" and len(str(value)) == 2:
            # Similar three-letter codes can belong to other countries: UK is not UKR.
            raise ValueError(f"Unknown country {value!r}. Use ISO 3166-1 alpha-3 codes, such as 'DEU'")
        by_text = {text.lower(): code for code, name in known.items() for text in (str(name), str(code))}
        words = set(str(value).lower().replace("_", " ").split())
        matches = [text for text in by_text if words and words <= set(text.replace("_", " ").split())][:3]
        matches = matches or difflib.get_close_matches(str(value).lower(), by_text, n=3, cutoff=0.6)
        suggestions = list(dict.fromkeys(by_text[match] for match in matches))
        if suggestions:
            hint = "Did you mean " + " or ".join(repr(code) for code in suggestions) + "?"
        elif len(known) <= 30:
            hint = f"Valid values: {list(known)}"
        else:
            hint = f"Valid values are codes such as {list(known)[:3]}"
        raise ValueError(f"Unknown {what} {value!r}. {hint}")


def _check_years(years: list, known: pd.Series) -> None:
    first, last = int(known.min()), int(known.max())
    for year in years:
        if isinstance(year, (str, bool)) or not first <= year <= last or year != int(year):
            raise ValueError(f"Unknown year {year!r}. The data covers {first} to {last}.")


def cached_sources() -> list:
    """Sources with at least one cached release, or an error if there are none."""
    found = [name for name in schema.source_info()["source"] if cache.releases(name)]
    if not found:
        raise cache.CacheEmptyError("No data yet. Download it with: energyalmanac.update('ember')")
    return found


def get(
    country=None,
    metric=None,
    technology=None,
    year=None,
    source="ember",
    release: Optional[str] = None,
    unit: Optional[str] = None,
    top: Optional[int] = None,
) -> pd.DataFrame:
    """Statistics as a long table with one value per row.

    Args:
        country: ISO 3166-1 alpha-3 code(s), e.g. ``"DEU"``. Kosovo is ``"XKX"``.
        metric: ``"capacity"`` (GW), ``"generation"``, ``"demand"``, ``"net_imports"`` (TWh) and/or
            ``"emissions"`` (Mt), or a calculated figure such as ``"capacity_factor"``. ``None`` means all
            except the calculated ones, which are listed in ``docs/figures.md``.
        technology: Technology code(s), e.g. ``"solar"``.
        year: Year(s), e.g. ``2024`` or ``range(2015, 2025)``.
        source: Source name(s). ``None`` means all with cached data.
        release: Cached release of the source. The default is the latest.
        unit: Convert the values with energyunits, e.g. to ``"MW"`` or ``"PJ"``. Needs a single metric.
        top: Only the largest values, sorted, e.g. the 10 countries with the most solar capacity. Needs a
            single metric, technology, year and source.

    Every filter accepts one value or an iterable, and ``None`` means all. Unknown values raise a
    ``ValueError``. Valid values without data give an empty table and a warning. A missing value is
    ``NaN``; a zero was reported as zero.

    The technologies include aggregates and their parts, so do not sum over all of them.

    If a total rests on incomplete fuel data, sums and figures that energyalmanac calculates from it are
    ``NaN``, and their ``source_label`` says so. A total that the source reports is kept. Both give a warning.
    """
    result = lookup(country, metric, technology, year, source, release, unit, top)
    if "incomplete" in result.attrs:
        warnings.warn(result.attrs["incomplete"], stacklevel=2)
    return result


def lookup(
    country=None, metric=None, technology=None, year=None, source="ember", release=None, unit=None, top=None
) -> pd.DataFrame:
    """Like :func:`get`, but incomplete totals are only described in ``attrs["incomplete"]``."""
    # The filters are used more than once, which would exhaust a generator.
    country, metric, technology, year = (
        None if value is None else as_list(value) for value in (country, metric, technology, year)
    )
    info = schema.source_info().set_index("source")
    source_names = cached_sources() if source is None else as_list(source)
    check_known(source_names, info["name"].to_dict(), "source")
    tables = [cache.read(name, release) for name in source_names]
    gaps = [cache.read_incomplete(name, release) for name in source_names]
    all_years = pd.concat([table["year"].agg(["min", "max"]) for table in tables])

    names = {name: name for name in [*schema.UNITS, *schema.figures()["figure"]]}
    if country is not None:
        check_known(country, schema.countries().set_index("country")["name"].to_dict(), "country")
        tables = [table[table["country"].isin(country)] for table in tables]
        gaps = [gap[gap["country"].isin(country)] for gap in gaps]
    if metric is not None:
        check_known(metric, names, "metric")
    if technology is not None:
        check_known(technology, schema.technologies().set_index("code")["label"].to_dict(), "technology")
    if year is not None:
        _check_years(year, all_years)
    tables = [_without_incomplete_sums(table, gap) for table, gap in zip(tables, gaps)]
    data = pd.concat(tables, ignore_index=True)
    if metric is not None:
        data = _with_figures(data, dict(zip(source_names, gaps)), country, metric, year)
    before = data
    selected = pd.Series(True, index=data.index)
    if technology is not None:
        selected &= data["technology"].isin(technology)
    if year is not None:
        selected &= data["year"].isin(year)

    result = data[selected].reset_index(drop=True)
    incomplete = [_behind(result, name, gap, year) for name, gap in zip(source_names, gaps)]
    if top is not None:
        result = _largest(result, top)
    if result.empty:
        result.attrs["note"] = f"No data for this combination of filters. {_why_empty(before)}"
        warnings.warn(result.attrs["note"], stacklevel=3)
    if unit is not None:
        result = _convert(result, unit)
    result.attrs["attribution"] = [info.loc[name, "attribution"] for name in source_names]
    found = [(info.loc[name, "name"], gap) for name, gap in zip(source_names, incomplete) if len(gap)]
    if found:
        texts = [f"{name}: {completeness.describe(gap)}" for name, gap in found]
        result.attrs["incomplete"] = f"Incomplete fuel data in {'. In '.join(texts)}. {_INCOMPLETE}"
        short = "; ".join(completeness.describe(gap, names=False) for _, gap in found)
        result.attrs["incomplete_short"] = f"Fuel data is incomplete for {short}."
    return result


_INCOMPLETE = "Reported totals cover only the rest, and nothing is calculated from them."


def _without_incomplete_sums(data: pd.DataFrame, gaps: pd.DataFrame) -> pd.DataFrame:
    """Leave out incomplete sums that energyalmanac calculated. Reported values always stay as they are."""
    rows = (data["status"] == "derived") & completeness.matches(data, gaps)
    if not rows.any():
        return data
    return data.assign(
        value=data["value"].mask(rows), source_label=data["source_label"].mask(rows, completeness.LABEL)
    )


def _behind(result: pd.DataFrame, source: str, gaps: pd.DataFrame, years: Optional[list]) -> pd.DataFrame:
    """The incomplete totals among the rows of a result, and those behind figures that were left out."""
    rows = result[result["source"] == source]
    direct = gaps[completeness.matches(gaps, rows)]
    # A figure can also depend on the year before, and a growth rate on the first requested year.
    left_out = rows[(rows["source_label"] == completeness.LABEL) & ~rows["metric"].isin(schema.UNITS)]
    needed = set(left_out["year"]) | set(left_out["year"] - 1) | set(years or [])
    behind = gaps[gaps["country"].isin(left_out["country"]) & gaps["year"].isin(needed)]
    return pd.concat([direct, behind])


def _why_empty(data: pd.DataFrame) -> str:
    """What the sources do have for the requested countries and metrics."""
    data = data.dropna(subset="value")
    if data.empty:
        return "The sources have none of these metrics for these countries."
    years = f"{data['year'].min()} to {data['year'].max()}"
    return f"There is data for {years} and these technologies: {', '.join(sorted(set(data['technology'])))}."


def _with_figures(data: pd.DataFrame, gaps: dict, countries, metrics: list, years) -> pd.DataFrame:
    """The rows of the requested metrics, with the calculated ones added."""
    tables = [data[data["metric"].isin(metrics)]]
    for name in metrics:
        if name in schema.UNITS:
            continue
        for source, rows in data.groupby("source", sort=False):
            tables.append(figures.calculate(name, rows, countries, years, gaps[source]))
    return pd.concat(tables, ignore_index=True)


def _largest(data: pd.DataFrame, top: int) -> pd.DataFrame:
    if (data[["metric", "technology", "year", "source"]].nunique() > 1).any():
        raise ValueError("top needs a single metric, technology, year and source")
    if top < 1:
        raise ValueError("top must be at least 1")
    return data.dropna(subset="value").nlargest(top, "value").reset_index(drop=True)


def _convert(data: pd.DataFrame, unit: str) -> pd.DataFrame:
    units = data["unit"].unique()
    if len(units) > 1:
        raise ValueError(f"A unit needs a single metric, but the result has values in {', '.join(units)}")
    if len(units) == 0 or unit == units[0]:
        return data
    try:
        values = Quantity(data["value"].to_numpy(), units[0]).to(unit).value
    except EnergyUnitsError as error:
        raise ValueError(f"Cannot convert {units[0]} to {unit!r}: {error}") from error
    return data.assign(value=values, unit=unit)


def profile(country: str, year: int, source: str = "ember", release: Optional[str] = None) -> pd.DataFrame:
    """Capacity, generation and emissions of one country and year, one row per technology.

    Rows follow the technology tree, and ``parent`` names the aggregate a technology belongs to.
    ``NaN`` means that the source reports no value.
    """
    for name, value in (("country", country), ("source", source)):
        if not isinstance(value, str):
            raise TypeError(f"profile needs one {name}, got {value!r}")
    if isinstance(year, Iterable):
        raise TypeError(f"profile needs one year, got {year!r}")
    data = get(country=country, year=year, source=source, release=release)

    tree = schema.technologies()
    table = tree.loc[tree["code"].isin(data["technology"]), ["code", "label", "parent"]]
    table = table.rename(columns={"code": "technology"}).reset_index(drop=True)
    for metric in ("capacity", "generation", "emissions"):
        unit = schema.UNITS[metric]
        rows = data[data["metric"] == metric].set_index("technology")
        table[f"{metric}_{unit}"] = table["technology"].map(rows["value"]).astype(float)
        table[f"{metric}_basis"] = table["technology"].map(rows["basis"])
    table.insert(0, "country", country)
    table.insert(1, "year", year)
    table["source"] = source
    table["release"] = data["release"].iloc[0] if len(data) else None
    table.attrs = data.attrs
    return table


def sources() -> pd.DataFrame:
    """Licence, attribution, links and cached releases of every source, and of the LCOE report.

    One row per source and cached release. A source without cached data has one row with an empty
    release.
    """
    rows = []
    for info in schema.source_info().to_dict("records"):
        cached = cache.releases(info["source"])
        for release in cached or [None]:
            meta = cache.read_meta(info["source"], release) if release else {}
            rows.append(
                {
                    **info,
                    "release": release,
                    "retrieved": meta.get("retrieved"),
                    "sha256": meta.get("sha256"),
                }
            )
    # Part of the package, so there is always one release and nothing was downloaded.
    rows.append({**schema.lcoe_source().iloc[0], "release": "2025", "retrieved": None, "sha256": None})
    return pd.DataFrame(rows)
