"""Answers of the MCP server and the HTTP API, with their provenance.

Each function returns a dict for JSON, a string for CSV or the bytes of a PNG image.

Both servers call these functions, which only read the cache and never download anything.

Sources that may not be redistributed are left out, because a server can be open to others. A server
that only its own user can reach may set ``allow_restricted`` to include them.
"""

import functools
import json
import threading
from typing import Annotated, Literal, Optional, Union

import pandas as pd
from pydantic import Field

from . import cache, comparison, costs, figures, query, schema

INSTRUCTIONS = """\
National electricity statistics by country, technology and year: capacity (GW), generation (TWh),
power-sector emissions (Mt), demand and net imports (TWh), and figures calculated from them, such as
emissions per kWh, capacity factors, shares and growth rates.

- Always give the unit, and cite both the source of the data and energyalmanac, as in "citation".
- "basis" is the definition of a value, for example net or gross. "mixed" means that it varies, and
  "unknown" that the source does not say.
- null means that a source reports no value. It is not zero.
- If a "note" says that fuel data is incomplete, tell the user. Never use such a total for a trend.
- Technologies form a tree with aggregates and their parts, so never add up all rows.
- The "reasons" of a comparison are possible causes, not proven ones. If two sources share an upstream
  source, their agreement is not independent confirmation.
- Ember's emissions are lifecycle CO2e, not combustion CO2. This also applies to emissions per kWh.
- Rows with the status "derived" are calculated by energyalmanac, not reported by the source. Say so.
- Demand, net imports and import_share only have the technology "total".
- The latest year is provisional.
- LCOE has its own tool. It is a model result for new plants in 2025, not a statistic or a market price.
  Always state the 5% real discount rate and the carbon price of 50 USD/t, and that the report does not
  give a price year. It excludes grid and system costs, taxes and subsidies. "lcos" is the cost of storage
  without charging, so do not compare it with LCOE.
"""

MAX_ROWS = 1000

#: Limits for one request, far above what an answer with MAX_ROWS rows can use.
MAX_VALUES = 300
MAX_TEXT = 100
MAX_COUNTRY_YEARS = 2000
MAX_FIGURE_COUNTRIES = 1500

#: Every calculation needs memory for its tables, and several at once would not be faster.
MAX_WAIT_SECONDS = 10
_calculating = threading.Lock()

TOTAL_ONLY = (
    "Only totals, because several countries and years were requested without a technology. "
    "For a breakdown, name technologies, or request a single country or year."
)

allow_restricted = False

# The types also describe the parameters to assistants and in the documentation of the HTTP API.
Codes = Union[str, list[str], None]
Country = Annotated[Codes, Field(description="ISO 3166-1 alpha-3 code or codes, such as DEU")]
Metric = Annotated[
    Codes,
    Field(
        description="capacity, generation, emissions, demand, net_imports, or a calculated figure such as "
        "emission_intensity, capacity_factor or generation_share. All are in the options"
    ),
]
Technology = Annotated[
    Codes,
    Field(
        description="Technology code or codes from the options, such as solar. If omitted, several countries "
        "over several years give only the total, except in CSV files. Otherwise all technologies"
    ),
]
Year = Annotated[
    Union[int, list[int], None], Field(description="Year or years, such as 2024. All years if omitted")
]
Source = Annotated[Codes, Field(description="Source or sources, such as ember or eia")]
Sources = Annotated[list[str], Field(description="Two or more sources to compare")]
Unit = Annotated[
    Optional[str], Field(description="Convert the values, such as MW for capacity or PJ for generation")
]
Top = Annotated[
    Optional[int],
    Field(
        ge=1,
        description="Only the largest values, sorted, such as the 10 countries with the most solar "
        "capacity. Needs a single metric, technology, year and source",
    ),
]
Limit = Annotated[int, Field(ge=1, le=MAX_ROWS, description="Largest number of rows to return")]
TableFormat = Annotated[
    Literal["json", "csv"],
    Field(description="json, or csv for a file in which every row has its citation"),
]
Format = Annotated[
    Literal["json", "csv", "chart", "waterfall", "changes"],
    Field(
        description="json, csv for a file in which every row has its citation, or a PNG image. A chart needs "
        "a single metric: several years give lines, one year gives bars or dots, "
        "and two years of many countries give two dots for each. A waterfall shows which "
        "technologies explain the change between two years. It needs one country, one of capacity, "
        "generation or emissions, exactly two years and no technology. The format changes is a waterfall "
        "without the bars of the two totals, for changes that are small next to them, such as in one year"
    ),
]
LcoeTechnology = Annotated[
    Codes,
    Field(
        description="Plant type or types from the options, such as gas_ccgt or nuclear_near_term, or a "
        "group such as gas, nuclear or renewables"
    ),
]
LcoeFormat = Annotated[
    Literal["json", "csv", "chart", "waterfall"],
    Field(
        description="json, csv for a file in which every row has its citation, chart for a PNG image, or "
        "waterfall for a PNG image with the cost parts of a single plant, such as investment and fuel"
    ),
]
Search = Annotated[
    Optional[str], Field(description="Only list countries whose name or code contains this text")
]


class BusyError(RuntimeError):
    """Too many calculations at once. The same request can work a little later."""


def _limited(function):
    """Check the size of the arguments, and let only one calculation run at a time."""

    @functools.wraps(function)
    def limited(*args, **kwargs):
        args = [_distinct(value) for value in args]
        kwargs = {name: _distinct(value) for name, value in kwargs.items()}
        if not _calculating.acquire(timeout=MAX_WAIT_SECONDS):
            raise BusyError("The server is busy. Try again in a few seconds")
        try:
            return function(*args, **kwargs)
        finally:
            _calculating.release()

    return limited


def _distinct(value):
    """An argument without repeated values, or an error if it is too large to be meant seriously."""
    if not isinstance(value, (list, tuple)):
        _check_text(value)
        return value
    for item in value:
        _check_text(item)
    distinct = list(dict.fromkeys(value))
    if len(distinct) > MAX_VALUES:
        raise ValueError(f"A filter can have at most {MAX_VALUES} values, but got {len(distinct)}")
    return distinct


def _check_text(value) -> None:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise ValueError(f"A value can have at most {MAX_TEXT} characters, but got {value[:20]!r}...")


def list_options(search: Search = None) -> dict:
    """List valid countries, technologies, metrics and sources, with the years each source covers."""
    countries = schema.countries()
    if search:
        text = countries["country"] + " " + countries["name"]
        countries = countries[text.str.contains(search, case=False, regex=False)]
    sources = []
    for name in schema.source_info()["source"]:
        if not _is_allowed(name):
            continue
        if cache.releases(name):
            data = cache.read(name)
            years = {"first_year": int(data["year"].min()), "last_year": int(data["year"].max())}
            metrics = [metric for metric in schema.UNITS if (data["metric"] == metric).any()]
            sources.append({**_source(name), **years, "metrics": metrics})
        else:
            sources.append({"source": name, "release": None, "note": "No cached data"})
    return {
        "metrics": schema.UNITS,
        "calculated_figures": _records(schema.figures()[["figure", "unit", "label", "formula"]]),
        "technologies": _records(schema.technologies()[["code", "parent", "label", "note"]]),
        "countries": dict(zip(countries["country"], countries["name"])),
        "sources": sources,
        "lcoe": {
            "technologies": _records(costs.technologies()),
            "countries": costs.countries(),
            "source": _source(costs.SOURCE),
        },
        "citation": schema.CITATION,
    }


@_limited
def get_statistics(
    country: Country = None,
    metric: Metric = None,
    technology: Technology = None,
    year: Year = None,
    source: Source = "ember",
    unit: Unit = None,
    top: Top = None,
    limit: Limit = 200,
    format: Format = "json",
) -> Union[dict, str, bytes]:
    """Look up statistics or figures calculated from them. Each row is one value with its unit and definition.

    The result can also be a CSV file or a simple chart.
    """
    if source is None:
        names = [name for name in query.cached_sources() if _is_allowed(name)]
    else:
        names = query.as_list(source)
    _check_allowed(names)
    _check_figures(country, metric, names)
    if format in ("waterfall", "changes"):
        return _draw_change(country, metric, technology, year, names, unit, top, format == "waterfall")
    # A CSV file has no place for the note, so it keeps all technologies.
    total_only = technology is None and format != "csv" and _suits_totals(country, metric, year, names)
    if total_only:
        technology = "total"
    if format == "chart":
        from . import chart  # slow to import, and only needed here

        if technology is None:
            technology = chart.default_technologies(metric)
    data = query.lookup(
        country=country, metric=metric, technology=technology, year=year, source=names, unit=unit, top=top
    )
    if format == "chart":
        lines = [*filter(None, [data.attrs.get("incomplete_short")]), *_citation(names)]
        data = _with_eu(data, names)
        return chart.draw(data, lines, provisional={name: _latest_year(name) for name in names})
    if format == "csv":
        return _csv(data, names, limit)
    response = _response(data.drop(columns="release"), names, limit)
    if total_only:
        response["note"] = " ".join(filter(None, [TOTAL_ONLY, response.get("note")]))
    return response


@_limited
def compare_sources(
    country: Country = None,
    metric: Metric = None,
    technology: Technology = None,
    year: Year = None,
    sources: Sources = ("ember", "eia"),
    limit: Limit = 200,
    format: TableFormat = "json",
) -> Union[dict, str]:
    """Compare sources side by side and name possible causes of the differences.

    Without a technology, the table has the most detailed technologies that both sources report.
    difference is value_b - value_a, and relative_difference is relative to value_a.
    """
    _check_allowed(sources)
    if len(sources) > 1:
        _check_comparison(country, year, sources)
    data = comparison.compare(
        country=country, metric=metric, year=year, technology=technology, sources=sources
    )
    if format == "csv":
        return _csv(data.assign(reasons=data["reasons"].map("; ".join)), sources, limit)
    response = _response(data.drop(columns=["release_a", "release_b"]), sources, limit)
    used = {code for row in response["rows"] for code in row["reasons"]}
    explanations = schema.reasons().set_index("code")["explanation"]
    response["reason_codes"] = {code: explanations[code] for code in sorted(used)}
    return response


@_limited
def country_profile(
    country: Annotated[str, Field(description="ISO 3166-1 alpha-3 code, such as DEU")],
    year: int,
    source: Annotated[str, Field(description="One source, such as ember or eia")] = "ember",
    format: TableFormat = "json",
) -> Union[dict, str]:
    """Show all technologies of one country and year. The units are in the column names."""
    _check_allowed([source])
    data = query.profile(country, year, source=source)
    if format == "csv":
        return _csv(data, [source], MAX_ROWS)
    return _response(data.drop(columns=["source", "release"]), [source], MAX_ROWS)


@_limited
def get_lcoe(
    country: Country = None,
    technology: LcoeTechnology = None,
    limit: Limit = 200,
    format: LcoeFormat = "json",
) -> Union[dict, str, bytes]:
    """Look up levelised costs of electricity (LCOE) of new power plants, for 21 countries in 2025.

    Each row has the total in USD/MWh, its parts such as investment and fuel, and the assumptions. Not every
    country has every technology.
    """
    if format == "chart":
        from . import chart  # slow to import, and only needed here

        data = costs.lcoe(country, technology or costs.MAIN_TECHNOLOGIES)
        return chart.draw_lcoe(data, _citation([costs.SOURCE]))
    data = costs.lcoe(country, technology)
    if format == "waterfall":
        from . import chart

        return chart.draw_lcoe_parts(data, _citation([costs.SOURCE]))
    if format == "csv":
        return _csv(data, [costs.SOURCE], limit)
    return _response(data.drop(columns=["source", "release"]), [costs.SOURCE], limit)


def _with_eu(data: pd.DataFrame, sources: list) -> pd.DataFrame:
    """Add the share of the EU to a chart of one share for all its countries."""
    metrics, technologies = data["metric"].unique(), data["technology"].unique()
    if (
        set(data["country"]) != set(schema.EU27)
        or len(metrics) != 1
        or metrics[0] not in ("capacity_share", "generation_share", "emissions_share")
        or len(technologies) != 1
    ):
        return data
    years = sorted(set(data["year"]))
    tables = [
        figures.eu_shares(metrics[0], cache.read(name), years, cache.read_incomplete(name))
        for name in sources
    ]
    together = pd.concat(tables)
    return pd.concat([data, together[together["technology"].isin(technologies)]], ignore_index=True)


def _draw_change(country, metric, technology, year, sources: list, unit, top, with_totals: bool) -> bytes:
    """Waterfall chart of the change between two years."""
    single = [None if value is None else set(query.as_list(value)) for value in (country, metric, sources)]
    if (
        any(value is None or len(value) != 1 for value in single)
        or not single[1] <= {"capacity", "generation", "emissions"}
        or year is None
        or len(set(query.as_list(year))) != 2
        or technology is not None
        or top is not None
    ):
        raise ValueError(
            "A waterfall needs one country, one of capacity, generation or emissions, exactly two years and "
            "one source. It always shows all technologies, so leave out technology and top"
        )
    from . import chart  # slow to import, and only needed here

    data = query.lookup(country=country, metric=metric, year=year, source=sources, unit=unit)
    if "incomplete_short" in data.attrs:
        raise ValueError(f"No waterfall, because it would be wrong. {data.attrs['incomplete_short']}")
    if data["year"].nunique() != 2:
        raise ValueError(f"A waterfall needs data for both years. {data.attrs.get('note', '')}".strip())
    provisional = _latest_year(sources[0])
    return chart.draw_change(data, _citation(sources), provisional, with_totals)


def _suits_totals(country, metric, year, sources: list) -> bool:
    """Whether a request without a technology is a comparison of countries over time.

    All technologies would be too many rows or lines. Shares and utilisation need the technologies.
    """
    if country is None or len(set(query.as_list(country))) < 2:
        return False
    if year is not None and len(set(query.as_list(year))) < 2:
        return False
    # An unknown source gets its error message from the lookup.
    if not all(cache.releases(name) and _has_totals(name) for name in sources):
        return False
    known = schema.figures()
    per_technology = set(known.loc[known["chart"] != "total", "figure"])
    return metric is None or not per_technology & set(query.as_list(metric))


def _has_totals(source: str) -> bool:
    return bool((cache.read(source)["technology"] == "total").any())


def _latest_year(source: str) -> int:
    """The last year of a source, which is provisional."""
    return int(cache.read(source)["year"].max())


def _is_allowed(source: str) -> bool:
    info = schema.source_info().set_index("source")["redistributable"]
    return allow_restricted or info.get(source) != "no"


def _check_allowed(sources: list) -> None:
    for name in sources:
        if not _is_allowed(name):
            raise ValueError(f"This server does not offer {name!r}, because its terms bar redistribution")


def _check_figures(country, metric, sources: list) -> None:
    """Figures are calculated for all years of a country, so many at once need much memory."""
    calculated = set(schema.figures()["figure"]).intersection(query.as_list(metric))
    countries = len(schema.countries()) if country is None else len(query.as_list(country))
    if len(calculated) * countries * len(sources) > MAX_FIGURE_COUNTRIES:
        raise ValueError(
            f"{len(calculated)} calculated figures for {countries} countries and {len(sources)} sources "
            "are too many at once. "
            "Choose fewer figures, countries or sources"
        )


def _check_comparison(country, year, sources: list) -> None:
    """Every row of a comparison is explained one by one, which takes long for all countries and years."""
    query.check_known(sources, schema.source_info().set_index("source")["name"].to_dict(), "source")
    tables = [cache.read(name) for name in sources]
    if country is None:
        countries = max(table["country"].nunique() for table in tables)
    else:
        countries = len(query.as_list(country))
    years = max(table["year"].nunique() for table in tables) if year is None else len(query.as_list(year))
    if countries * years > MAX_COUNTRY_YEARS:
        raise ValueError(
            f"A comparison of {countries} countries and {years} years is too large. "
            "Choose a year, or fewer countries"
        )


def _response(data: pd.DataFrame, sources: list, limit: int) -> dict:
    response = {
        "citation": " ".join(_citation(sources)),
        "sources": [_source(name) for name in sources],
        "row_count": len(data),
        "rows": _records(data.head(limit)),
    }
    notes = []
    if len(data) > limit:
        notes.append(f"Cut to the first {limit} of {len(data)} rows. Use more filters to see the rest.")
    elif data.empty:
        notes.append(data.attrs.get("note", "No data for this combination of filters."))
    if "incomplete" in data.attrs:
        notes.append(data.attrs["incomplete"])
    if notes:
        response["note"] = " ".join(notes)
    return response


def _csv(data: pd.DataFrame, sources: list, limit: int) -> str:
    """A CSV file. It has no place for a note, so too many rows are an error instead of being cut."""
    if len(data) > limit:
        raise ValueError(f"The result has {len(data)} rows, but the limit is {limit}. Use more filters")
    if "source" in data:
        citations = {name: " ".join(_citation([name])) for name in sources}
        data = data.assign(citation=data["source"].map(citations))
    else:
        data = data.assign(citation=" ".join(_citation(sources)))
    return data.to_csv(index=False, lineterminator="\n")


def _citation(sources: list) -> list:
    """The sources of the data with their release, and this package."""
    found = [_source(name) for name in sources]
    data = "; ".join(f"{info['attribution']}, release {info['release']}" for info in found)
    disclaimer = [costs.DISCLAIMER] if costs.SOURCE in sources else []
    return [f"Data: {data}.", *disclaimer, f"Compiled with {schema.CITATION}"]


def _source(name: str) -> dict:
    """Provenance of the latest cached release, or of the LCOE report."""
    if name == costs.SOURCE:
        info, release, retrieved = schema.lcoe_source().iloc[0], costs.RELEASE, None
    else:
        info = schema.source_info().set_index("source").loc[name]
        release = cache.releases(name)[-1]
        retrieved = cache.read_meta(name, release).get("retrieved")
    return {
        "source": name,
        "name": info["name"],
        "release": release,
        "retrieved": retrieved,
        "licence": info["licence"],
        "attribution": info["attribution"],
        "note": info["note"],
    }


def _records(data: pd.DataFrame) -> list:
    """Rows as plain Python values, with null for missing ones."""
    return json.loads(data.to_json(orient="records", double_precision=6))
