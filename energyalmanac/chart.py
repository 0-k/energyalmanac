"""Simple charts of statistics as PNG images, sized for a 16:9 slide.

Several years give lines, but two years of many countries give two dots for each. A single year
gives bars, or dots next to a small table for many rows, or to compare two or three series. A
waterfall shows how parts add up to a change or a total. Unit, definition, source and release are
part of the image, so that they stay with it when copied.

The style follows charts of The Economist and the principles of Edward Tufte: names next to the data
instead of a legend, light grid lines, no frame, and nothing that is not needed to read the values.
"""

import io
import pathlib
import threading
from typing import Optional

import numpy as np
import pandas as pd
from matplotlib import font_manager, style
from matplotlib.figure import Figure
from matplotlib.path import Path
from matplotlib.textpath import TextPath
from matplotlib.ticker import MaxNLocator

from . import schema
from .costs import PARTS
from .figures import MAIN_TECHNOLOGIES, contributions

MAX_LINES = 8
MAX_CATEGORIES = 30
#: More bars than this are heavy to look at, so they become dots.
MAX_BARS = 20
MAX_SERIES_PER_CATEGORY = 3

#: A server draws one chart at a time. Many at once would not be faster, but need much more memory.
_DRAWING = threading.Lock()

_TITLES = {
    "capacity": "Installed capacity",
    "generation": "Electricity generation",
    "emissions": "Power-sector emissions",
    "demand": "Electricity demand",
    "net_imports": "Net electricity imports",
}
#: What a share is a share of, for the title of a chart with a single technology.
_SHARES = {
    "capacity_share": "installed capacity",
    "generation_share": "electricity generation",
    "emissions_share": "power-sector emissions",
}
#: Shorter than in technologies.csv, to fit next to a line or bar.
_SHORT = {"coal_total": "Coal"}
#: Countries that need "the" in a sentence, besides all "Islands".
_WITH_ARTICLE = {
    "Bahamas",
    "Central African Republic",
    "Comoros",
    "Congo",
    "Congo (DRC)",
    "Dominican Republic",
    "Gambia",
    "Maldives",
    "Netherlands",
    "Seychelles",
    "United Arab Emirates",
    "United Kingdom",
    "United States",
}
_SOURCES = {"ember": "Ember"}
_BASES = {
    "combustion_co2": "combustion CO₂",
    "lifecycle_co2e": "lifecycle CO₂e",
    "mixed": "mixed definitions",
    "unknown": "definition not stated",
}

# Neighbours in this order stay distinguishable with colour vision deficiencies, so never change it.
_COLORS = ["#0f5c8e", "#d9543f", "#17998c", "#c78a0a", "#8a5aa0", "#5f8f2f", "#a0466f", "#3f8fd0"]
#: The same colours, but dark enough for text.
_TEXT_COLORS = ["#0f5c8e", "#b83a26", "#0e7268", "#8a5f00", "#744789", "#48701f", "#8c3a5f", "#2a6ea6"]
#: Rises and falls in a waterfall. Not green and red, because a fall can be good or bad.
_RISE, _FALL = 0, 1
_INK, _SECONDARY, _GRID = "#1a1a1a", "#5c6066", "#d9dcdf"
#: Behind the row of a group of countries.
_BAND = "#eceff1"
#: The earlier and the later of two years.
_YEAR_COLORS = ["#8fa3b0", "#0f5c8e"]
_YEAR_TEXT_COLORS = ["#5c6f7c", "#0f5c8e"]
_GROUPS = {"EU27": "EU27"}

_PART_LABELS = {
    "investment": "Investment",
    "decommissioning": "Decommissioning",
    "fuel": "Fuel",
    "om_fixed": "Fixed O&M",
    "om_variable": "Variable O&M",
    "carbon": "Carbon",
}

# Sizes are in points.
_WIDTH, _HEIGHT, _MARGIN = 691.2, 388.8, 22
_TITLE, _SUBTITLE, _LABEL, _SCALE, _SOURCE = 17, 11, 10, 9, 8

# The font is part of the package, so that charts look the same on every computer.
_FONT = "IBM Plex Sans"
for _file in sorted((pathlib.Path(__file__).parent / "fonts").glob("*.ttf")):
    font_manager.fontManager.addfont(_file)
# The default style, because the settings of the computer could change anything else.
_STYLE = ["default", {"font.family": [_FONT, "DejaVu Sans"]}]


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
    with _DRAWING, style.context(_STYLE):
        return _draw(data.assign(provisional=data["year"] == data["source"].map(provisional or {})), citation)


def _draw(data: pd.DataFrame, citation: list) -> bytes:
    metrics = data["metric"].unique()
    if len(metrics) != 1:
        raise ValueError(f"A chart needs data for exactly one metric, but got {list(metrics) or 'no rows'}")
    if data["value"].notna().sum() < 2:
        raise ValueError("A chart needs at least two values. Use more years, countries or technologies")
    # Years without any value before or after the data would only be empty space.
    known = data.loc[data["value"].notna(), "year"]
    data = data[data["year"].between(known.min(), known.max())]
    others = [name for name in ("country", "technology", "source") if data[name].nunique() > 1]
    # Two years of many countries would be a tangle of lines, so they become two dots in each row.
    two_years = (
        data["year"].nunique() == 2 and others == ["country"] and data["country"].nunique() > MAX_LINES
    )
    lines = data["year"].nunique() > 1 and not two_years
    all_main = set(data["technology"]) == set(MAIN_TECHNOLOGIES)
    data = data.assign(
        country=data["country"].map(_labels(schema.countries(), "country", "name") | _GROUPS),
        technology=data["technology"].map(_labels(schema.technologies(), "code", "label") | _SHORT),
        source=data["source"].map(lambda name: _SOURCES.get(name, name.upper())),
    )
    if lines and all_main and data["country"].nunique() == data["source"].nunique() == 1:
        data = _fold_smallest(data)
    varying = [name for name in ("country", "technology", "source") if data[name].nunique() > 1]

    notes = []
    if "EU27" in set(data["country"]):
        notes.append("EU27: all 27 countries together, so large producers count for more.")
    if data["metric"].iloc[0] in _SHARES and data["technology"].nunique() == 1:
        if set(data["basis"].dropna()) - {"mixed"}:
            notes.append(f"Definition: {_basis(data['basis'].dropna().unique())}.")
        else:
            notes.append("Definitions such as gross or net vary by country or fuel.")
    citation = [*filter(None, [" ".join(notes)]), *citation]
    figure, axes = _canvas(*_texts(data, two_years), citation)
    if two_years:
        varying.append("year")
        data = data.sort_values("year", kind="stable").astype({"year": str})
    (_lines if lines else _compare)(axes, data, varying)
    return _png(figure)


def draw_lcoe(data: pd.DataFrame, citation: list) -> bytes:
    """PNG with one bar or dot per row of a table from :func:`energyalmanac.lcoe`."""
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
    with _DRAWING, style.context(_STYLE):
        figure, axes = _canvas(*_lcoe_texts(data), citation)
        _compare(axes, data, varying)
        return _png(figure)


def draw_change(
    data: pd.DataFrame, citation: list, provisional: Optional[int] = None, with_totals: bool = True
) -> bytes:
    """PNG of a waterfall from the total of one year to that of another, with the change by technology.

    ``data`` is a table as for :func:`energyalmanac.figures.contributions`. ``provisional`` is the provisional
    year of the source, whose bar is hollow. Without totals, the bars start at zero change and the totals are
    only named below the title, which suits changes that are small next to them.
    """
    parts = contributions(data)
    first, last = parts.columns[:2]
    labels = _labels(schema.technologies(), "code", "label") | _SHORT
    totals = data[data["technology"] == "total"].set_index("year")["value"]
    title = _TITLES[data["metric"].iloc[0]]
    country = _labels(schema.countries(), "country", "name")[data["country"].iloc[0]]
    title = f"Change in {title[0].lower()}{title[1:]} in {_in_sentence(country)}, {first}–{last}"
    basis = _basis(data.loc[data["technology"].isin(["total", *parts.index]), "basis"].unique())
    subtitle = f"{data['unit'].iloc[0]} ({basis}), changes calculated by energyalmanac"
    if provisional in (first, last):
        subtitle += f", {provisional} provisional"
    ends = [(str(year), totals[year], year == provisional) for year in (first, last)]
    if not with_totals:
        decimals = _decimals(totals.max())
        texts = [f"{totals[year]:,.{decimals}f} in {year}" for year in (first, last)]
        subtitle += f". Total: {texts[0]}, {texts[1]}"
        ends = [("Total change", totals[last] - totals[first], provisional in (first, last))]
    with _DRAWING, style.context(_STYLE):
        figure, axes = _canvas(title, subtitle, citation)
        _waterfall(axes, ends, parts["change"].rename(labels), signed=not with_totals)
        return _png(figure)


def draw_lcoe_parts(data: pd.DataFrame, citation: list) -> bytes:
    """PNG of a waterfall with the cost parts of one plant from :func:`energyalmanac.lcoe`."""
    if len(data) != 1:
        plants = data["country"] + " " + data["technology"] + " " + data["design"].fillna("")
        found = f"{len(data)} plants: {'; '.join(plants.str.strip()[:5])}" if len(data) else "no plant"
        raise ValueError(f"A waterfall shows the cost parts of a single plant, but the filters give {found}")
    plant = data.iloc[0]
    parts = plant[PARTS].astype(float).dropna().rename(_PART_LABELS)
    rest = plant["value"] - parts.sum()
    if abs(rest) >= 0.05:
        parts["Not itemised"] = rest
    data = data.assign(
        country=data["country"].map(_labels(schema.countries(), "country", "name")), technology=data["label"]
    )
    with _DRAWING, style.context(_STYLE):
        figure, axes = _canvas(*_lcoe_texts(data), citation)
        _waterfall(axes, [("Total", plant["value"], False)], parts)
        return _png(figure)


def _lcoe_texts(data: pd.DataFrame) -> tuple:
    """Title and subtitle."""
    storage = data["measure"].iloc[0] == "lcos"
    title = "Levelised cost of storage" if storage else "Levelised cost of electricity"
    if data["country"].nunique() == 1:
        title += f" in {_in_sentence(data['country'].iloc[0])}"
    if data["technology"].nunique() == 1:
        title += f": {data['technology'].iloc[0]}"
    subtitle = f"USD/MWh, {data['discount_rate'].iloc[0]:.0%} real discount rate"
    if data["carbon"].notna().any():
        subtitle += f", {data['carbon_price'].iloc[0]:.0f} USD/t CO₂"
    subtitle += ", without charging costs" if storage else ", without grid costs"
    return title + ", 2025", subtitle + ", price year not stated"


def _canvas(title: str, subtitle: str, citation: list) -> tuple:
    """Figure with all text around the chart, and axes that fill the space between."""
    figure = Figure(figsize=(_WIDTH / 72, _HEIGHT / 72), dpi=200, facecolor="white")
    y = _HEIGHT - 9
    for text, size, weight, color in (
        (title, _TITLE, "bold", _INK),
        (subtitle, _SUBTITLE, "normal", _SECONDARY),
    ):
        for line in _wrap(text, size, weight):
            y -= 1.3 * size
            _write(figure, line, y, size, weight, color)
        y -= 2
    top = y - 30
    y = 14
    for line in reversed([line for text in citation for line in _wrap(text, _SOURCE)]):
        _write(figure, line, y, _SOURCE, "normal", _SECONDARY)
        y += 1.45 * _SOURCE
    axes = figure.add_axes((0, 0, 1, 1))
    axes.spines[:].set_visible(False)
    axes.tick_params(length=0, labelbottom=False, labelleft=False)
    axes.set_axisbelow(True)
    _place(axes, _MARGIN, y + 8, _WIDTH - _MARGIN, top)
    return figure, axes


def _write(figure, text: str, y: float, size: float, weight: str, color: str) -> None:
    figure.text(_MARGIN / _WIDTH, y / _HEIGHT, text, fontsize=size, fontweight=weight, color=color)


def _place(axes, left: float, bottom: float, right: float, top: float) -> None:
    axes.set_position((left / _WIDTH, bottom / _HEIGHT, (right - left) / _WIDTH, (top - bottom) / _HEIGHT))


def _edges(axes) -> tuple:
    """Left, bottom, right and top of the axes."""
    left, bottom, right, top = axes.get_position().extents
    return left * _WIDTH, bottom * _HEIGHT, right * _WIDTH, top * _HEIGHT


def _text_width(text: str, size: float, weight: str = "normal") -> float:
    if not text.strip():
        return 0
    font = font_manager.FontProperties(weight=weight)
    return TextPath((0, 0), text, size=size, prop=font).get_extents().x1


def _wrap(text: str, size: float, weight: str = "normal", width: float = _WIDTH - 2 * _MARGIN) -> list:
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and _text_width(longer, size, weight) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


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


def _in_sentence(country: str) -> str:
    """The name of a country as it follows "in"."""
    name = country.removeprefix("The ").removesuffix(" (the)")
    return f"the {name}" if name != country or name in _WITH_ARTICLE or "Islands" in name else name


def _number(value: float) -> str:
    size = abs(value)
    text = f"{value:,.0f}" if size >= 100 or value == int(value) else f"{value:,.{1 if size >= 10 else 2}f}"
    return text.replace("-", "−")


def _ticks(low: float, high: float, count: int) -> tuple:
    """Round values for the scale, and its limits. Intervals that are mostly empty are left out."""
    ticks = MaxNLocator(nbins=count, steps=[1, 2, 2.5, 5, 10]).tick_values(low, high)
    if len(ticks) > 2 and high < (ticks[-2] + ticks[-1]) / 2:
        ticks = ticks[:-1]
    if len(ticks) > 2 and low > (ticks[0] + ticks[1]) / 2:
        ticks = ticks[1:]
    room = 0.03 * (high - low)
    bottom = ticks[0] if low >= ticks[0] else low - room
    return ticks, bottom, ticks[-1] if high <= ticks[-1] else high + room


def _lines(axes, data: pd.DataFrame, varying: list) -> None:
    names = data[varying].agg(", ".join, axis=1) if varying else pd.Series("", index=data.index)
    order = list(dict.fromkeys(names))
    if len(order) > MAX_LINES:
        raise ValueError(
            f"The chart would have {len(order)} lines, but at most {MAX_LINES} are readable. "
            "Choose fewer countries, technologies or sources, or a single year for bars"
        )
    # A missing year is a gap in the line, not zero.
    first, last = int(data["year"].min()), int(data["year"].max())
    data = data.assign(name=names)
    table = data.pivot(index="year", columns="name", values="value").reindex(range(first, last + 1))[order]

    # The names of the lines are on the right, and the years below.
    left, bottom, right, top = _edges(axes)
    right -= 12 + max(sum(_label_widths(table, name)) for name in table)
    bottom += 16
    _place(axes, left, bottom, right, top)
    ticks, low, high = _ticks(min(0, table.min().min()), max(0, table.max().max()), 5)
    axes.set_ylim(low, high)
    axes.set_yticks(ticks)
    axes.grid(axis="y", color=_GRID, linewidth=0.8)
    axes.axhline(0, color=_INK, linewidth=1, zorder=1.5, clip_on=False)
    # The scale is above the grid lines, and the data start to the right of it.
    scale = [_number(tick) for tick in ticks]
    for tick, text in zip(ticks, scale):
        _annotate(axes, text, (0, tick), (0, 3), axes.get_yaxis_transform(), color=_SECONDARY, va="bottom")
    space = max(_text_width(text, _SCALE) for text in scale) + 14
    per_point = (last - first) / (right - left - space - 5)
    axes.set_xlim(first - space * per_point, last + 5 * per_point)
    years = _years(first, last)
    axes.set_xticks(years)
    axes.tick_params(axis="x", length=3, color=_SECONDARY)
    for number, year in enumerate(years):
        new_century = number == 0 or year // 100 != years[number - 1] // 100
        text = str(year) if new_century else f"{year % 100:02d}"
        _annotate(axes, text, (year, 0), (0, -6), axes.get_xaxis_transform(), ha="center", va="top")

    provisional = data[data["provisional"]].pivot(index="year", columns="name", values="value")
    for color, name in zip(_COLORS, order):
        line = table[name]
        axes.plot(line.index, line, color=color, linewidth=2.3, solid_capstyle="round", clip_on=False)
        # Dots show the value that is written next to the line, and single years between gaps.
        dots = line[(line.shift().isna() & line.shift(-1).isna()) | (line.index == line.last_valid_index())]
        _dots(axes, dots, color, color)
        if name in provisional:
            _dots(axes, provisional[name], color, "white")
    _name_lines(axes, table)


def _dots(axes, line: pd.Series, color: str, fill: str) -> None:
    axes.plot(
        line.index,
        line,
        color=color,
        linestyle="none",
        marker="o",
        markersize=5.5,
        markerfacecolor=fill,
        markeredgewidth=1.6,
        clip_on=False,
        zorder=3,
    )


def _years(first: int, last: int) -> list:
    """All years, or for a long period round years together with the first and last one."""
    step = next(step for step in (1, 5, 10, 20, 50) if (last - first) / step <= 16)
    between = [year for year in range(first + 1, last) if year % step == 0]
    return [first, *(year for year in between if min(year - first, last - year) > step / 2), last]


def _end(line: pd.Series) -> tuple:
    """Last value of a line and its text, with the year if the line ends early."""
    year = line.last_valid_index()
    if year is None:
        return None, np.nan, ""
    return year, line[year], _number(line[year]) + (f" ({year})" if year < line.index[-1] else "")


def _label_widths(table: pd.DataFrame, name: str) -> tuple:
    return _text_width(name, _LABEL, "bold") + (5 if name else 0), _text_width(_end(table[name])[2], _LABEL)


def _name_lines(axes, table: pd.DataFrame) -> None:
    """Name and last value of every line at the right edge, without overlaps."""
    colors = dict(zip(table, zip(_COLORS, _TEXT_COLORS)))
    table = table.dropna(axis="columns", how="all")
    ends = pd.Series({name: _end(table[name])[1] for name in table}).sort_values()
    left, bottom, right, top = _edges(axes)
    low, high = axes.get_ylim()
    heights = _spread(ends.to_numpy(), 13.5 / (top - bottom) * (high - low), low, high)
    for (name, value), height in zip(ends.items(), heights):
        year, _, text = _end(table[name])
        line_color, text_color = colors[name]
        # A label that had to move, or whose line ends early, needs a connection.
        moved = abs(height - value) / (high - low) * (top - bottom) > 4 or year < table.index[-1]
        x = 1 + 10 / (right - left)
        options = {"textcoords": axes.get_yaxis_transform(), "va": "center_baseline", "fontsize": _LABEL}
        axes.annotate(
            name or text,
            (year, value),
            (x, height),
            color=text_color if name else _INK,
            fontweight="bold" if name else "normal",
            annotation_clip=False,
            arrowprops=(
                {"arrowstyle": "-", "color": line_color, "linewidth": 0.8, "shrinkA": 1, "shrinkB": 4}
                if moved
                else None
            ),
            **options,
        )
        if name:
            x += _label_widths(table, name)[0] / (right - left)
            axes.annotate(text, (year, value), (x, height), color=_INK, annotation_clip=False, **options)


def _spread(values, gap: float, low: float, high: float) -> list:
    """Move sorted values as little as possible, so that they are one gap apart and within the limits."""
    steps = gap * np.arange(len(values))
    rest = values - steps
    count = range(len(values))
    # The closest sequence that never falls (isotonic regression).
    rising = [max(min(rest[i : k + 1].mean() for k in count[n:]) for i in count[: n + 1]) for n in count]
    return list(np.clip(rising, low, max(low, high - steps[-1])) + steps)


def _compare(axes, data: pd.DataFrame, varying: list) -> None:
    """Bars for a few values of a single series, otherwise dots."""
    if len(varying) > 2:
        raise ValueError(
            "A chart of one year can compare two of country, technology and source, not all three"
        )
    # The dimension with fewer values becomes the colour.
    varying = sorted(varying, key=lambda name: data[name].nunique())
    category, series = varying[-1], varying[0] if len(varying) == 2 else None
    dots = series is not None or data[category].nunique() > MAX_BARS
    if dots and series is None:
        data, series = data.assign(year=data["year"].astype(str)), "year"
    names = list(dict.fromkeys(data[series])) if dots else [""]
    table = data.assign(name=data[series] if dots else "").pivot(
        index=category, columns="name", values="value"
    )
    table = table[names]
    if len(table) > MAX_CATEGORIES or len(names) > MAX_SERIES_PER_CATEGORY:
        raise ValueError(
            f"The chart would have {len(table)} x {len(names)} values, but at most {MAX_CATEGORIES} x "
            f"{MAX_SERIES_PER_CATEGORY} are readable. Choose fewer countries, technologies or sources"
        )
    # Two years are in the order of the later one.
    order = table.iloc[:, -1] if series == "year" else table.max(axis=1)
    table = table.loc[order.sort_values(na_position="first").index]

    # Few rows stay together at the top instead of filling the image.
    left, bottom, right, top = _edges(axes)
    top += 0 if dots else 14
    bottom = max(bottom, top - 30 * len(table))
    start = left + max(_text_width(name, _LABEL) for name in table.index) + 12
    _place(axes, start, bottom, right, top)
    axes.set_ylim(-0.5, len(table) - 0.5)
    size = _row_text_size(axes, len(table))
    for row, name in enumerate(table.index):
        style = {"size": size, "color": _INK, "weight": "bold" if name in _GROUPS.values() else "normal"}
        _annotate(axes, name, (0, row), (left - start, 0), axes.get_yaxis_transform(), **style)
    if dots:
        percent = data["unit"].iloc[0] == "%"
        _dot_rows(axes, table, by_year=series == "year", percent=percent, left_edge=left)
    else:
        _bar_rows(axes, table)
    axes.axvline(0, color=_INK, linewidth=1, zorder=1.5, clip_on=False)


def _row_text_size(axes, count: int) -> float:
    """Smaller text for many rows, so that they do not touch."""
    _, bottom, _, top = _edges(axes)
    return min(_LABEL, 0.85 * (top - bottom) / count)


def _bar_rows(axes, table: pd.DataFrame) -> None:
    # Every bar has its value, so a scale would only repeat them.
    values = table.iloc[:, 0]
    size = _row_text_size(axes, len(values))
    axes.barh(range(len(values)), values.fillna(0), height=0.62, color=_COLORS[0])
    for row, value in enumerate(values):
        text, color = ("no data", _SECONDARY) if pd.isna(value) else (_number(value), _INK)
        _annotate(axes, text, (max(np.nan_to_num(value), 0), row), (6, 0), size=size, color=color)
    low, high = min(0, values.min()), max(0, values.max())
    axes.set_xlim(low, high + 0.09 * (high - low) or 1)


def _dot_rows(axes, table: pd.DataFrame, by_year=False, percent=False, left_edge=0.0) -> None:
    """Dots on a common scale, and a table with the values. Its header names the colours."""
    whole = percent and len(table) > MAX_BARS

    def text_of(value) -> str:
        if pd.isna(value):
            return "no data"
        if whole and 0 < value < 1:
            return "<1"
        return f"{value:.0f}".replace("-", "−") if whole and abs(value) >= 1 else _number(value)

    colors, text_colors = _COLORS, _TEXT_COLORS
    if by_year:
        colors, text_colors = _YEAR_COLORS[-table.shape[1] :], _YEAR_TEXT_COLORS[-table.shape[1] :]
    row_size = _row_text_size(axes, len(table))
    texts = table.map(text_of)
    headers = {name: f"● {name}" for name in table}
    widths = [
        max(
            _text_width(headers[name], _LABEL, "bold"),
            *(_text_width(text, _LABEL) for text in texts[name]),
        )
        for name in table
    ]
    left, bottom, right, top = _edges(axes)
    edge = right - sum(widths) - 18 * len(widths) - 12
    _place(axes, left, bottom, edge, top)
    across = axes.get_yaxis_transform()
    last = len(table) - 0.5
    ticks, low, high = _ticks(min(0, table.min().min()), max(0, table.max().max()), 4)
    axes.set_xlim(low, high)
    axes.set_xticks(ticks)
    axes.grid(axis="x", color=_GRID, linewidth=0.8)
    for tick in ticks:
        _annotate(axes, _number(tick), (tick, last), (0, 5), ha="center", va="baseline")
    row_height, per_point = (top - bottom) / len(table), (high - low) / (edge - left)
    for row, name in enumerate(table.index):
        if name in _GROUPS.values():
            # From the name to the last value.
            width = edge - left
            ends = ((left_edge - left - 4) / width, (right - left + 4) / width)
            band = {"color": _BAND, "linewidth": 0, "zorder": 0, "clip_on": False}
            axes.fill_between(ends, row - 0.5, row + 0.5, transform=across, **band)
    if table.shape[1] == 1:
        # A thin line leads from the name to the dot.
        axes.hlines(range(len(table)), 0, table.iloc[:, 0], color=colors[0], linewidth=0.8, alpha=0.3)
    else:
        axes.hlines(
            range(len(table)),
            table.min(axis=1),
            table.max(axis=1),
            color=_GRID,
            linewidth=min(4, 0.25 * row_height),
        )
    size = min(8.5, 0.55 * row_height)
    for row, values in enumerate(table.to_numpy()):
        for value, numbers in _same_place(values, per_point):
            _split_dot(axes, value, row, [colors[number] for number in numbers], size)
    x = 12
    for number, (name, width) in enumerate(zip(table, widths)):
        x += 18 + width
        header = {"size": _LABEL, "weight": "bold", "color": text_colors[number], "va": "baseline"}
        _annotate(axes, name, (1, last), (x, 5), across, ha="right", **header)
        start = x - _text_width(headers[name], _LABEL, "bold")
        _annotate(axes, "●", (1, last), (start, 5), across, **header | {"color": colors[number]})
        for row, text in enumerate(texts[name]):
            color = _SECONDARY if text == "no data" else _INK
            weight = "bold" if table.index[row] in _GROUPS.values() else "normal"
            style = {"ha": "right", "size": row_size, "color": color, "weight": weight}
            _annotate(axes, text, (1, row), (x, 0), across, **style)


def _same_place(values, distance: float) -> list:
    """Values with the positions of the series that have them. Values within the distance are one value."""
    places = []
    for number in np.argsort(values, kind="stable"):
        if np.isnan(values[number]):
            continue
        if places and values[number] - places[-1][0] < distance:
            places[-1][1].append(int(number))
        else:
            places.append((values[number], [int(number)]))
    return [(value, sorted(numbers)) for value, numbers in places]


def _split_dot(axes, x: float, y: float, colors: list, size: float) -> None:
    """Dot with a part for every series, because dots at the same place would hide each other."""
    options = {"linestyle": "none", "markeredgewidth": 0, "clip_on": False, "zorder": 3}
    axes.plot(x, y, marker="o", color="white", markersize=size + 0.5, **options)
    angle = 360 / len(colors)
    for number, color in enumerate(colors):
        # The first part is on the left.
        start = 90 + number * angle
        marker = Path.wedge(start, start + angle) if len(colors) > 1 else "o"
        axes.plot(x, y, marker=marker, color=color, markersize=size - 0.5, **options)


def _annotate(axes, text: str, point: tuple, offset: tuple, coordinates="data", **style) -> None:
    """Text at an offset in points."""
    style = {"va": "center_baseline", "size": _SCALE, "color": _SECONDARY} | style
    axes.annotate(
        text, point, offset, coordinates, textcoords="offset points", annotation_clip=False, **style
    )


def _texts(data: pd.DataFrame, two_years: bool = False) -> tuple:
    """Title and subtitle."""
    titles = _TITLES | _labels(schema.figures(), "figure", "label")
    metric = data["metric"].iloc[0]
    whole = _SHARES.get(metric) if data["technology"].nunique() == 1 else None
    title = f"{data['technology'].iloc[0]} share of {whole}" if whole else titles[metric]
    if data["country"].nunique() == 1:
        title += f" in {_in_sentence(data['country'].iloc[0])}"
    if not whole and data["technology"].nunique() == 1 and data["technology"].iloc[0] != "Total":
        title += f": {data['technology'].iloc[0].lower()}"
    drawn = data[data["value"].notna()]
    first, last = drawn["year"].min(), drawn["year"].max()
    title += f", {first}" if first == last else f", {first} and {last}" if two_years else f", {first}–{last}"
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
    if whole:
        low_carbon = data["technology"].iloc[0] == "Low-carbon"
        subtitle = f"{'Renewables and nuclear, ' if low_carbon else ''}% of the total, calculated"
    provisional = sorted(drawn.loc[drawn["provisional"], "year"].unique())
    if provisional:
        subtitle += f", {' and '.join(map(str, provisional))} provisional"
    return title, subtitle


def _basis(codes) -> str:
    return _BASES["mixed"] if len(codes) > 1 else _BASES.get(codes[0], codes[0])


def _decimals(largest: float) -> int:
    """The same decimals for all numbers of a waterfall, so that a reader can add them up."""
    return 0 if largest >= 1000 else 1 if largest >= 10 else 2


def _waterfall(axes, ends: list, steps: pd.Series, signed: bool = False) -> None:
    """Totals as grey bars, and between them each step from the level that the one before has reached.

    ``ends`` has the name and value of the last total, or of the first and the last one, and whether it is
    provisional. The scale includes zero, so that the steps can be compared with the totals. ``signed`` is for
    a total that is itself a change.
    """
    left, bottom, right, top = _edges(axes)
    count = len(ends) + len(steps)
    width = (right - left) / count
    names = [*(name for name, *_ in ends[:-1]), *steps.index, ends[-1][0]]
    lines = [_wrap(name, _SCALE, "normal", width - 4) for name in names]
    bottom += 8 + 1.25 * _SCALE * max(map(len, lines))
    top += 6
    _place(axes, left, bottom, right, top)
    thickness = min(0.66, 60 / width)

    level = ends[0][1] if len(ends) > 1 else 0.0
    levels = [level, *(level + steps.cumsum())]
    totals = [value for _, value, _ in ends]
    highest = max(*levels, *totals)
    axes.set_xlim(-0.5, count - 0.5)
    axes.set_ylim(min(0, *levels), highest)
    decimals = _decimals(max(highest, -min(levels)))

    def label(position, height, text, color) -> None:
        options = {"ha": "center", "va": "baseline", "size": _LABEL, "color": color}
        if signed and height < 0:
            # The zero line can be at the same height, and would cross the number out.
            options["bbox"] = {"facecolor": "white", "edgecolor": "none", "pad": 0.5}
        _annotate(axes, text, (position, height), (0, 4), **options)

    for position, (_, value, provisional) in zip([0, count - 1][-len(ends) :], ends):
        fill = {"facecolor": "white" if provisional else _SECONDARY, "edgecolor": _SECONDARY}
        axes.bar(position, value, width=thickness, linewidth=1.6, clip_on=False, **fill)
        text = f"{value:{'+' if signed else ''},.{decimals}f}".replace("-", "−")
        label(position, max(value, 0), text, _INK)
    offset = len(ends) - 1
    for number, change in enumerate(steps):
        start, end = levels[number], levels[number + 1]
        color = _RISE if change > 0 else _FALL
        bar_color, text_color = _COLORS[color], _TEXT_COLORS[color]
        text = f"{change:+,.{decimals}f}".replace("-", "−")
        if not text.strip("+−0.,"):
            text, bar_color, text_color = text[1:], _SECONDARY, _SECONDARY
        axes.bar(offset + number, change, bottom=start, width=thickness, color=bar_color)
        # The bar of a very small step can be thinner than a pixel, but a line is always visible.
        sides = (offset + number - thickness / 2, offset + number + thickness / 2)
        axes.hlines(end, *sides, color=bar_color, linewidth=0.8)
        label(offset + number, max(start, end), text, text_color)
    # Thin lines carry each level to the next bar.
    for number, height in enumerate(levels[1 - offset :], start=1 - offset):
        position = offset + number - 1
        gap = (position + thickness / 2, position + 1 - thickness / 2)
        axes.hlines(height, *gap, color=_SECONDARY, linewidth=0.8, clip_on=False)
    axes.axhline(0, color=_INK, linewidth=1, zorder=1.5, clip_on=False)
    for position, text in enumerate(lines):
        ink = {"color": _INK, "weight": "bold"} if position in (offset - 1, count - 1) else {"color": _INK}
        for row, line in enumerate(text):
            offsets = (0, -6 - 1.25 * _SCALE * row)
            _annotate(
                axes,
                line,
                (position, 0),
                offsets,
                axes.get_xaxis_transform(),
                ha="center",
                va="top",
                **ink,
            )
