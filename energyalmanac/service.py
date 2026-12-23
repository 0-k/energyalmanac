"""Answers of the MCP server and the HTTP API, as plain dicts with their provenance.

Both servers call these functions, which only read the cache and never download anything.

Sources that may not be redistributed are left out, because a server can be open to others. A server
that only its own user can reach may set ``allow_restricted`` to include them.
"""

import json
from typing import Annotated, Optional, Union

import pandas as pd
from pydantic import Field

from . import cache, comparison, query, schema

INSTRUCTIONS = """\
National electricity statistics by country, technology and year: capacity (GW), generation (TWh) and
power-sector emissions (Mt).

- Always give the unit, the source and its release, and the attribution from "sources".
- "basis" is the definition of a value, for example net or gross. "mixed" means that it varies, and
  "unknown" that the source does not say.
- null means that a source reports no value. It is not zero.
- Technologies form a tree with aggregates and their parts, so never add up all rows.
- The "reasons" of a comparison are possible causes, not proven ones. If two sources share an upstream
  source, their agreement is not independent confirmation.
- Ember's emissions are lifecycle CO2e, not combustion CO2.
"""

MAX_ROWS = 1000

allow_restricted = False

# The types also describe the parameters to assistants and in the documentation of the HTTP API.
Codes = Union[str, list[str], None]
Country = Annotated[Codes, Field(description="ISO 3166-1 alpha-3 code or codes, such as DEU")]
Metric = Annotated[Codes, Field(description="capacity, generation and/or emissions")]
Technology = Annotated[Codes, Field(description="Technology code or codes from the options, such as solar")]
Year = Annotated[
    Union[int, list[int], None], Field(description="Year or years, such as 2024. All years if omitted")
]
Source = Annotated[Codes, Field(description="Source or sources, such as ember or eia")]
Sources = Annotated[list[str], Field(description="Two or more sources to compare")]
Unit = Annotated[
    Optional[str], Field(description="Convert the values, such as MW for capacity or PJ for generation")
]
Limit = Annotated[int, Field(ge=1, le=MAX_ROWS, description="Largest number of rows to return")]
Search = Annotated[
    Optional[str], Field(description="Only list countries whose name or code contains this text")
]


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
        "technologies": _records(schema.technologies()[["code", "parent", "label", "note"]]),
        "countries": dict(zip(countries["country"], countries["name"])),
        "sources": sources,
    }


def get_statistics(
    country: Country = None,
    metric: Metric = None,
    technology: Technology = None,
    year: Year = None,
    source: Source = "ember",
    unit: Unit = None,
    limit: Limit = 200,
) -> dict:
    """Look up capacity, generation or emissions. Each row is one value with its unit and definition."""
    if source is None:
        names = [name for name in query.cached_sources() if _is_allowed(name)]
    else:
        names = query.as_list(source)
    _check_allowed(names)
    data = query.get(
        country=country, metric=metric, technology=technology, year=year, source=names, unit=unit
    )
    return _response(data.drop(columns="release"), names, limit)


def compare_sources(
    country: Country = None,
    metric: Metric = None,
    technology: Technology = None,
    year: Year = None,
    sources: Sources = ("ember", "eia"),
    limit: Limit = 200,
) -> dict:
    """Compare sources side by side and name possible causes of the differences.

    Without a technology, the table has the most detailed technologies that both sources report.
    difference is value_b - value_a, and relative_difference is relative to value_a.
    """
    _check_allowed(sources)
    data = comparison.compare(
        country=country, metric=metric, year=year, technology=technology, sources=sources
    )
    response = _response(data.drop(columns=["release_a", "release_b"]), sources, limit)
    used = {code for row in response["rows"] for code in row["reasons"]}
    explanations = schema.reasons().set_index("code")["explanation"]
    response["reason_codes"] = {code: explanations[code] for code in sorted(used)}
    return response


def country_profile(
    country: Annotated[str, Field(description="ISO 3166-1 alpha-3 code, such as DEU")],
    year: int,
    source: Annotated[str, Field(description="One source, such as ember or eia")] = "ember",
) -> dict:
    """Show all technologies of one country and year. The units are in the column names."""
    _check_allowed([source])
    data = query.profile(country, year, source=source)
    return _response(data.drop(columns=["source", "release"]), [source], MAX_ROWS)


def _is_allowed(source: str) -> bool:
    info = schema.source_info().set_index("source")["redistributable"]
    return allow_restricted or info.get(source) != "no"


def _check_allowed(sources: list) -> None:
    for name in sources:
        if not _is_allowed(name):
            raise ValueError(f"This server does not offer {name!r}, because its terms bar redistribution")


def _response(data: pd.DataFrame, sources: list, limit: int) -> dict:
    response = {
        "sources": [_source(name) for name in sources],
        "row_count": len(data),
        "rows": _records(data.head(limit)),
    }
    if len(data) > limit:
        response["note"] = f"Cut to the first {limit} of {len(data)} rows. Use more filters to see the rest."
    elif data.empty:
        response["note"] = "The filters are valid, but the sources report nothing for this combination."
    return response


def _source(name: str) -> dict:
    """Provenance of the latest cached release, which all answers use."""
    info = schema.source_info().set_index("source").loc[name]
    release = cache.releases(name)[-1]
    return {
        "source": name,
        "name": info["name"],
        "release": release,
        "retrieved": cache.read_meta(name, release).get("retrieved"),
        "licence": info["licence"],
        "attribution": info["attribution"],
        "note": info["note"],
    }


def _records(data: pd.DataFrame) -> list:
    """Rows as plain Python values, with null for missing ones."""
    return json.loads(data.to_json(orient="records", double_precision=6))
