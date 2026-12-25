"""Simple charts of statistics as PNG images, sized for a 16:9 slide.

Several years give lines, and a single year gives bars. Unit, definition, source and release are part of the
image, so that they stay with it when it is copied.
"""

import io
import textwrap
import threading
from typing import Optional

import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from . import schema
from .figures import MAIN_TECHNOLOGIES

MAX_LINES = 8
MAX_CATEGORIES = 20
MAX_BARS_PER_CATEGORY = 3

#: A server draws one chart at a time. Many at once would not be faster, but need much more memory.
_DRAWING = threading.Lock()

_TITLES = {
    "capacity": "Installed capacity",
    "generation": "Electricity generation",
    "emissions": "Power-sector emissions",
    "demand": "Electricity demand",
    "net_imports": "Net electricity imports",
}
#: Shorter than in technologies.csv, to fit next to a line or bar.
_SHORT = {"coal_total": "Coal"}
_SOURCES = {"ember": "Ember"}
_BASES = {
    "combustion_co2": "combustion CO₂",
    "lifecycle_co2e": "lifecycle CO₂e",
    "mixed": "mixed definitions",
    "unknown": "definition not stated",
}

# Neighbours in this order stay distinguishable with colour vision deficiencies, so never change it.
_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
_INK, _SECONDARY, _GRID, _AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def default_technologies(metric) -> list:
    """What a chart of a metric shows if no technology is requested."""
    kinds = schema.figures().set_index("figure")["chart"].to_dict()
    kinds |= {"demand": "total", "net_imports": "total"}
    kind = kinds.get(metric if isinstance(metric, str) else (list(metric or []) or [None])[0], "main")
    if kind == "total":
        return ["total"]
    # The two groups of leftovers are too mixed for a meaningful utilisation.
    left_out = {"other_fossil", "other_renewables"} if kind == "plants" else set()
    return [name for name in MAIN_TECHNOLOGIES if name not in left_out]


def draw(data: pd.DataFrame, citation: list, provisional: Optional[dict] = None) -> bytes:
    """PNG of a table from :func:`energyalmanac.get`, which must hold a single metric.

    ``citation`` is a list of lines for the bottom of the image. ``provisional`` has the provisional year of
    each source, which gets hollow dots and is named below the title.
    """
    with _DRAWING:
        return _draw(data.assign(provisional=data["year"] == data["source"].map(provisional or {})), citation)


def _draw(data: pd.DataFrame, citation: list) -> bytes:
    metrics = data["metric"].unique()
    if len(metrics) != 1:
        raise ValueError(f"A chart needs data for exactly one metric, but got {list(metrics) or 'no rows'}")
    if data["value"].notna().sum() < 2:
        raise ValueError("A chart needs at least two values. Use more years, countries or technologies")
    lines = data["year"].nunique() > 1
    all_main = set(data["technology"]) == set(MAIN_TECHNOLOGIES)
    data = data.assign(
        country=data["country"].map(_labels(schema.countries(), "country", "name")),
        technology=data["technology"].map(_labels(schema.technologies(), "code", "label") | _SHORT),
        source=data["source"].map(lambda name: _SOURCES.get(name, name.upper())),
    )
    if lines and all_main and data["country"].nunique() == data["source"].nunique() == 1:
        data = _fold_smallest(data)
    varying = [name for name in ("country", "technology", "source") if data[name].nunique() > 1]

    figure, axes = _canvas()
    (_lines if lines else _bars)(axes, data, varying)
    _texts(figure, data, citation)
    return _png(figure)


def draw_lcoe(data: pd.DataFrame, citation: list) -> bytes:
    """PNG with one bar per row of a table from :func:`energyalmanac.lcoe`."""
    if data["value"].notna().sum() < 2:
        raise ValueError("A chart needs at least two values. Use more countries or technologies")
    if data["measure"].nunique() > 1:
        raise ValueError("Storage costs exclude charging, so a chart cannot mix them with LCOE")
    # Some countries have several designs of the same technology.
    several = data.duplicated(["country", "technology"], keep=False)
    data = data.assign(
        country=data["country"].map(_labels(schema.countries(), "country", "name")),
        technology=data["label"].where(~several, data["label"] + ", " + data["design"]),
    )
    varying = [name for name in ("country", "technology") if data[name].nunique() > 1]
    storage = data["measure"].iloc[0] == "lcos"
    title = "Levelised cost of storage" if storage else "Levelised cost of electricity"
    if data["country"].nunique() == 1:
        title += f" in {data['country'].iloc[0]}"
    if data["technology"].nunique() == 1:
        title += f": {data['technology'].iloc[0]}"
    subtitle = f"USD/MWh, {data['discount_rate'].iloc[0]:.0%} real discount rate"
    if data["carbon"].notna().any():
        subtitle += f", {data['carbon_price'].iloc[0]:.0f} USD/t CO₂"
    subtitle += ", without charging costs" if storage else ", without grid costs"
    subtitle += ", price year not stated"
    with _DRAWING:
        figure, axes = _canvas()
        _bars(axes, data, varying)
        # The licence of the report needs two more lines at the bottom.
        left, bottom, width, height = axes.get_position().bounds
        axes.set_position((left, bottom + 0.05, width, height - 0.05))
        _write(figure, title + ", 2025", subtitle, citation)
        return _png(figure)


def _canvas() -> tuple:
    figure = Figure(figsize=(9.6, 5.4), dpi=200, facecolor="white")
    axes = figure.add_axes((0.08, 0.17, 0.87, 0.65))
    axes.spines[:].set_visible(False)
    axes.tick_params(colors=_SECONDARY, length=0, labelsize=10)
    return figure, axes


def _png(figure) -> bytes:
    image = io.BytesIO()
    figure.savefig(image, format="png")
    return image.getvalue()


def _fold_smallest(data: pd.DataFrame) -> pd.DataFrame:
    """Add up the two smallest technologies, because nine lines are one too many. The label names both."""
    smallest = data.groupby("technology")["value"].sum().nsmallest(2).index
    rows = data["technology"].isin(smallest)
    first, second = data.loc[rows, "technology"].unique()
    folded = data[rows].groupby("year", as_index=False).first()
    folded["value"] = data[rows].groupby("year")["value"].sum(min_count=2).to_numpy()
    folded["technology"] = f"{first} + {second.lower()}"
    return pd.concat([data[~rows], folded], ignore_index=True)


def _labels(table: pd.DataFrame, code: str, label: str) -> dict:
    return table.set_index(code)[label].to_dict()


def _number(value: float, position=None) -> str:
    size = abs(value)
    return f"{value:,.0f}" if size >= 100 or value == int(value) else f"{value:,.{1 if size >= 10 else 2}f}"


def _lines(axes, data: pd.DataFrame, varying: list) -> None:
    names = data[varying].agg(", ".join, axis=1) if varying else pd.Series("", index=data.index)
    order = list(dict.fromkeys(names))
    if len(order) > MAX_LINES:
        raise ValueError(
            f"The chart would have {len(order)} lines, but at most {MAX_LINES} are readable. "
            "Choose fewer countries, technologies or sources, or a single year for bars"
        )
    # A missing year is a gap in the line, not zero.
    years = range(data["year"].min(), data["year"].max() + 1)
    data = data.assign(name=names)
    table = data.pivot(index="year", columns="name", values="value").reindex(years)[order]
    for color, name in zip(_COLORS, order):
        # The dots also show single years between gaps.
        axes.plot(
            table.index,
            table[name],
            color=color,
            linewidth=2,
            label=name,
            marker="o",
            markersize=4,
            clip_on=False,
        )
        hollow = data[data["provisional"] & (data["name"] == name)]
        axes.plot(
            hollow["year"],
            hollow["value"],
            color=color,
            linestyle="none",
            marker="o",
            markersize=5,
            markerfacecolor="white",
            markeredgewidth=1.5,
            clip_on=False,
            zorder=3,
        )

    low, high = min(0, table.min().min()), max(0, table.max().max())
    axes.set_ylim(low * 1.05, high * 1.05 or 1)
    axes.margins(x=0.02)
    axes.set_axisbelow(True)
    axes.grid(axis="y", color=_GRID, linewidth=0.8)
    axes.axhline(0, color=_AXIS, linewidth=0.8, zorder=1)
    axes.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=12))
    axes.yaxis.set_major_formatter(FuncFormatter(_number))
    # Leave room for the longest name and its value.
    axes.set_position((0.08, 0.17, 0.80 - 0.0075 * max(map(len, order)), 0.65))
    _name_lines(axes, table)


def _name_lines(axes, table: pd.DataFrame) -> None:
    """Name and last value of every line at the right edge, connected to its end and without overlaps."""
    # The connection has the colour of the line, because two lines can end at the same point.
    colors = dict(zip(table, _COLORS))
    table = table.dropna(axis="columns", how="all")
    ends = pd.Series({name: table[name].dropna().iloc[-1] for name in table}).sort_values()
    bottom, top = axes.get_ylim()
    gap = 0.062 * (top - bottom)
    heights = []
    for value in ends:
        heights.append(max(value, heights[-1] + gap) if heights else value)
    # Labels that were pushed beyond the top move down again, together with those below them.
    limit = top
    for number in reversed(range(len(heights))):
        heights[number] = min(heights[number], limit)
        limit = heights[number] - gap
    for (name, value), height in zip(ends.items(), heights):
        year = table[name].last_valid_index()
        text = _number(value) if name == "" else f"{name}  {_number(value)}"
        if year < table.index[-1]:
            text += f" ({year})"
        axes.annotate(
            text,
            (year, value),
            (1.03, height),
            textcoords=axes.get_yaxis_transform(),
            va="center",
            fontsize=10,
            color=_INK,
            annotation_clip=False,
            arrowprops={
                "arrowstyle": "-",
                "color": colors[name],
                "linewidth": 1.2,
                "shrinkA": 1,
                "shrinkB": 4,
            },
        )


def _bars(axes, data: pd.DataFrame, varying: list) -> None:
    if len(varying) > 2:
        raise ValueError(
            "A chart of one year can compare two of country, technology and source, not all three"
        )
    # The dimension with fewer values becomes the colour.
    varying = sorted(varying, key=lambda name: data[name].nunique())
    category, series = varying[-1], varying[0] if len(varying) == 2 else None
    names = list(dict.fromkeys(data[series])) if series else [""]
    table = data.assign(name=data[series] if series else "").pivot(
        index=category, columns="name", values="value"
    )
    table = table[names]
    if len(table) > MAX_CATEGORIES or len(names) > MAX_BARS_PER_CATEGORY:
        raise ValueError(
            f"The chart would have {len(table)} x {len(names)} bars, but at most {MAX_CATEGORIES} x "
            f"{MAX_BARS_PER_CATEGORY} are readable. Choose fewer countries, technologies or sources"
        )
    table = table.loc[table.max(axis=1).sort_values(na_position="first").index]

    height = 0.7 / len(names)
    fontsize = 9 if len(table) * len(names) <= MAX_CATEGORIES else 7
    for number, (color, name) in enumerate(zip(_COLORS, names)):
        positions = [row + 0.35 - height * (number + 0.5) for row in range(len(table))]
        axes.barh(positions, table[name].fillna(0), height=height * 0.88, color=color, label=name)
        for position, value in zip(positions, table[name]):
            text = "no data" if pd.isna(value) else _number(value)
            _annotate(axes, text, (0 if pd.isna(value) else max(value, 0), position), fontsize)
    axes.set_yticks(range(len(table)), table.index)
    axes.tick_params(axis="y", labelcolor=_INK)
    axes.axvline(0, color=_AXIS, linewidth=0.8)
    # Every bar has its value, so the axis would only repeat them.
    axes.set_xticks([])
    axes.margins(x=0.08, y=0.02)
    axes.set_position((0.21, 0.14, 0.74, 0.63 if series else 0.70))
    if series:
        _legend(axes, len(names))


def _annotate(axes, text: str, point: tuple, fontsize: int) -> None:
    axes.annotate(
        text,
        point,
        (6, 0),
        textcoords="offset points",
        va="center",
        fontsize=fontsize,
        color=_INK,
        annotation_clip=False,
    )


def _legend(axes, count: int) -> None:
    columns = min(count, 4)
    axes.figure.legend(
        *axes.get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.02, 0.86),
        ncols=columns,
        frameon=False,
        fontsize=9,
        labelcolor=_SECONDARY,
        handlelength=1.2,
    )


def _texts(figure, data: pd.DataFrame, citation: list) -> None:
    titles = _TITLES | _labels(schema.figures(), "figure", "label")
    title = titles[data["metric"].iloc[0]]
    if data["country"].nunique() == 1:
        title += f" in {data['country'].iloc[0]}"
    if data["technology"].nunique() == 1 and data["technology"].iloc[0] != "Total":
        title += f": {data['technology'].iloc[0].lower()}"
    drawn = data[data["value"].notna()]
    first, last = drawn["year"].min(), drawn["year"].max()
    title += f", {first}" if first == last else f", {first}–{last}"
    bases = {source: _basis(rows["basis"].unique()) for source, rows in data.groupby("source", sort=False)}
    if len(set(bases.values())) == 1:
        basis = next(iter(bases.values()))
    else:
        basis = ", ".join(f"{source}: {text}" for source, text in bases.items())
    if (data["status"] == "derived").all():
        # The label has the formula. Upper case only at its start.
        label = drawn["source_label"].iloc[0]
        basis = f"{label.lower()}; {basis}"
    subtitle = f"{data['unit'].iloc[0]} ({basis})".strip()
    provisional = sorted(drawn.loc[drawn["provisional"], "year"].unique())
    if provisional:
        subtitle += f", {' and '.join(map(str, provisional))} provisional"
    _write(figure, title, subtitle, citation)


def _write(figure, title: str, subtitle: str, citation: list) -> None:
    figure.text(0.03, 0.93, title, fontsize=16, fontweight="bold", color=_INK)
    figure.text(0.03, 0.88, subtitle, fontsize=11 if len(subtitle) < 110 else 9, color=_SECONDARY)
    figure.text(
        0.03,
        0.03,
        "\n".join(line for text in citation for line in textwrap.wrap(text, 150)),
        fontsize=8,
        color=_SECONDARY,
        linespacing=1.5,
    )


def _basis(codes) -> str:
    return _BASES["mixed"] if len(codes) > 1 else _BASES.get(codes[0], codes[0])
