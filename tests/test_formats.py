"""CSV files and charts of the servers."""

import io

import numpy as np
import pandas as pd
import pytest

from energyalmanac import chart, service
from energyalmanac.figures import contributions

GERMANY = {"country": "DEU", "metric": "generation", "year": 2024}


def image_text(monkeypatch, **filters):
    """All text in a chart."""
    figures = []
    png = chart._png

    def keep(figure):
        figures.append(figure)
        return png(figure)

    monkeypatch.setattr(chart, "_png", keep)
    assert service.get_statistics(**filters, format="chart").startswith(b"\x89PNG")
    (figure,) = figures
    (axes,) = figure.axes
    return "\n".join(text.get_text() for text in [*figure.texts, *axes.texts])


def table(values, technology="solar", metric="generation"):
    """Synthetic statistics: year -> value."""
    return pd.DataFrame(
        {
            "country": "DEU",
            "year": list(values),
            "metric": metric,
            "technology": technology,
            "value": list(values.values()),
            "unit": "TWh",
            "source": "ember",
            "source_label": "synthetic",
            "status": "unknown",
            "basis": "mixed",
        }
    )


@pytest.mark.parametrize(
    "answer",
    [
        lambda: service.list_options()["citation"],
        lambda: service.get_statistics(**GERMANY)["citation"],
        lambda: service.compare_sources(**GERMANY)["citation"],
        lambda: service.country_profile("DEU", 2024)["citation"],
        lambda: service.get_statistics(**GERMANY, format="csv"),
        lambda: service.compare_sources(**GERMANY, format="csv"),
        lambda: service.country_profile("DEU", 2024, format="csv"),
    ],
)
def test_every_answer_cites_the_package(both, answer):
    assert "https://github.com/0-k/energyalmanac" in answer()


def test_csv(both):
    answer = service.get_statistics(**GERMANY, source=["ember", "eia"], format="csv")
    data = pd.read_csv(io.StringIO(answer))
    assert len(data) == service.get_statistics(**GERMANY, source=["ember", "eia"])["row_count"]
    assert {"unit", "basis", "release"} <= set(data)
    for source, attribution in (("ember", "Ember, Yearly"), ("eia", "U.S. Energy Information")):
        assert data.loc[data["source"] == source, "citation"].str.contains(attribution).all()


def test_csv_of_a_comparison(both):
    data = pd.read_csv(io.StringIO(service.compare_sources(**GERMANY, format="csv")))
    assert data["citation"].str.contains("Ember, Yearly.*U.S. Energy Information").all()
    assert {"category_scope", "gross_net"} <= set(data["reasons"])  # not Python lists


def test_csv_is_never_cut(both):
    with pytest.raises(ValueError, match="limit is 3"):
        service.get_statistics(**GERMANY, limit=3, format="csv")


def test_chart_names_everything(both, monkeypatch):
    text = image_text(monkeypatch, **GERMANY, source=["ember", "eia"])
    for part in (
        "Electricity generation in Germany, 2024",
        "TWh (Ember: mixed definitions, EIA: net)",
        "Ember, Yearly Electricity Data, CC-BY-4.0, release 2026-12-01",
        "U.S. Energy Information Administration",
        "https://github.com/0-k/energyalmanac",
        "Coal",
    ):
        assert part in text
    assert "Fossil" not in text  # it would count coal and gas twice


def test_chart_of_nine_technologies_over_time(both, monkeypatch):
    text = image_text(monkeypatch, country="DEU", metric="generation")
    assert " + other renewables" in text or "Other renewables + " in text


COUNTRIES = {"country": ["DEU", "KEN"], "metric": "emissions"}


def test_several_countries_over_time_give_totals(both, monkeypatch):
    answer = service.get_statistics(**COUNTRIES)
    assert {row["technology"] for row in answer["rows"]} == {"total"}
    assert {row["country"] for row in answer["rows"]} == {"DEU", "KEN"}
    assert service.TOTAL_ONLY in answer["note"]
    assert "Power-sector emissions, " in image_text(monkeypatch, **COUNTRIES)


@pytest.mark.parametrize(
    "filters",
    [
        {**COUNTRIES, "country": "DEU"},
        {**COUNTRIES, "country": ["DEU", "DEU"]},
        {**COUNTRIES, "year": 2024},
        {**COUNTRIES, "metric": "generation_share"},
        {**COUNTRIES, "technology": ["coal_total", "gas"]},
    ],
)
def test_other_requests_keep_the_technologies(both, filters):
    answer = service.get_statistics(**filters)
    assert len({row["technology"] for row in answer["rows"]}) > 1
    assert service.TOTAL_ONLY not in answer.get("note", "")


def test_an_unknown_source_is_named(both):
    with pytest.raises(ValueError, match="Unknown source"):
        service.get_statistics(**COUNTRIES, source="embre")


def test_csv_keeps_the_technologies(both):
    data = pd.read_csv(io.StringIO(service.get_statistics(**COUNTRIES, limit=1000, format="csv")))
    assert data["technology"].nunique() > 1


def test_provisional_years_are_marked(monkeypatch):
    axes_seen = []
    monkeypatch.setattr(chart, "_name_lines", lambda axes, table: axes_seen.append(axes))
    titles = []
    canvas = chart._canvas
    monkeypatch.setattr(chart, "_canvas", lambda *texts: titles.append(texts[1]) or canvas(*texts))
    data = table({2023: 1.0, 2024: 2.0, 2025: 3.0})
    chart.draw(data, ["synthetic"], provisional={"ember": 2025})
    hollow = [line for line in axes_seen[0].lines if line.get_markerfacecolor() == "white"]
    assert [list(line.get_xdata()) for line in hollow] == [[2025]]
    chart.draw(data[data["year"] < 2025], ["synthetic"], provisional={"ember": 2025})
    assert titles[0].endswith(", 2025 provisional") and "provisional" not in titles[1]


def test_missing_values_are_not_zero(monkeypatch):
    lines = []
    monkeypatch.setattr(chart, "_name_lines", lambda axes, table: lines.append(table))
    chart.draw(table({2020: 1.0, 2021: np.nan, 2023: 3.0}), ["synthetic"])
    assert lines[0][""].isna().tolist() == [False, True, True, False]


def test_labels_do_not_overlap():
    axes = chart.Figure().add_subplot()
    axes.set_ylim(0, 100)
    ends = pd.DataFrame(
        {name: [value] for name, value in zip("abcdef", (99, 99, 98, 50, 50, 0))}, index=[2024]
    )
    chart._name_lines(axes, ends)
    heights = sorted({text.xyann[1] for text in axes.texts})  # name and value have the same
    points = axes.get_position().height * chart._HEIGHT / 100
    assert min(np.diff(heights)) * points > 12 and 0 <= heights[0] and heights[-1] <= 100


def test_labels_stay_where_they_fit():
    assert chart._spread(np.array([10.0, 50, 51, 90]), 5, 0, 100) == pytest.approx([10, 48, 53, 90])


def test_only_dots_at_the_same_place_are_split():
    assert chart._same_place(np.array([105.0, 98.6, 105.2]), 0.5) == [(98.6, [1]), (105.0, [0, 2])]
    assert chart._same_place(np.array([95.3, np.nan, 96.2]), 0.5) == [(95.3, [0]), (96.2, [2])]


@pytest.mark.parametrize("weight", ["normal", "bold"])
def test_font_comes_with_the_package(weight):
    font = chart.font_manager.FontProperties(family=chart._FONT, weight=weight)
    path = chart.font_manager.findfont(font, fallback_to_default=False)
    assert "energyalmanac" in path and "₂" in map(chr, chart.font_manager.get_font(path).get_charmap())


@pytest.mark.parametrize("first, count", [(2024, 2), (2015, 11), (1985, 5), (1900, 8)])
def test_years_of_the_axis(first, count):
    years = chart._years(first, 2025)
    assert (years[0], years[-1]) == (first, 2025) and count <= len(years) <= 17


@pytest.mark.parametrize(
    "values", [{2023: 0.0, 2024: 0.0}, {2023: -5.0, 2024: -3.0}, {2010: np.nan, 2024: 1, 2025: 2}]
)
def test_unusual_values_are_drawn(values):
    assert chart.draw(table(values), ["synthetic"]).startswith(b"\x89PNG")


def test_one_bar_for_each_country_of_the_eu(monkeypatch):
    codes = """AUT BEL BGR CYP CZE DEU DNK ESP EST FIN FRA GRC HRV HUN
    IRL ITA LTU LUX LVA MLT NLD POL PRT ROU SVK SVN SWE""".split()
    rows = [
        table({2025: 10.0 + number}, "low_carbon", "generation_share").assign(country=code)
        for number, code in enumerate(codes)
    ]
    label = "Calculated: technology / total"
    data = pd.concat(rows, ignore_index=True).assign(status="derived", source_label=label)
    figures = []
    monkeypatch.setattr(chart, "_png", figures.append)
    chart.draw(data, ["synthetic"])
    axes = figures[0].axes[0]
    row_height = axes.get_position().height * chart._HEIGHT / 27
    names = [text for text in axes.texts if text.get_text() in ("Sweden", "Austria")]
    assert len(axes.patches) == 27 and len(names) == 2
    assert all(text.get_size() < row_height for text in names)
    assert "renewables and nuclear / total" in figures[0].texts[1].get_text()


@pytest.mark.parametrize(
    "filters, message",
    [
        ({"country": "DEU"}, "exactly one metric"),
        ({**GERMANY, "technology": "solar"}, "at least two values"),
        ({"metric": "generation"}, "lines, but at most 8"),
        ({"metric": "generation", "year": 2024, "source": ["ember", "eia"]}, "not all three"),
        ({"metric": "generation", "year": 2024}, "are readable"),
    ],
)
def test_unreadable_charts_are_refused(both, filters, message):
    with pytest.raises(ValueError, match=message):
        service.get_statistics(**filters, format="chart")


CHANGE = {"country": "DEU", "metric": "generation", "year": [2023, 2024]}


def test_waterfall_explains_the_change(both, monkeypatch):
    drawn = []
    waterfall = chart._waterfall
    monkeypatch.setattr(chart, "_waterfall", lambda *a, **k: drawn.append(a) or waterfall(*a, **k))
    titles = []
    canvas = chart._canvas
    monkeypatch.setattr(chart, "_canvas", lambda *texts: titles.append(texts) or canvas(*texts))
    assert service.get_statistics(**CHANGE, format="waterfall").startswith(b"\x89PNG")
    ((_, ((_, first, _), (_, last, _)), steps),) = drawn
    assert first + steps.sum() == pytest.approx(last, abs=0.05)
    assert steps.is_monotonic_increasing and "Coal" in steps and "Fossil" not in steps
    ((title, subtitle, citation),) = titles
    assert title == "Change in electricity generation in Germany, 2023–2024"
    assert "changes calculated by energyalmanac" in subtitle
    assert "Ember, Yearly" in citation[0] and "github.com/0-k/energyalmanac" in citation[1]


@pytest.mark.parametrize(
    "change",
    [
        {"country": ["DEU", "KEN"]},
        {"metric": "emission_intensity"},
        {"year": 2024},
        {"year": None},
        {"technology": "solar"},
        {"source": ["ember", "eia"]},
        {"top": 3},
    ],
)
def test_waterfall_needs_one_change(both, change):
    with pytest.raises(ValueError, match="A waterfall needs one country"):
        service.get_statistics(**{**CHANGE, **change}, format="waterfall")


def parts(**values):
    """Synthetic statistics: technology -> values of 2020 and 2024."""
    return pd.concat(table(dict(zip((2020, 2024), pair)), name) for name, pair in values.items())


def test_contributions():
    # Nuclear closed, so it has no value any more.
    data = parts(total=(10.0, 9.0), coal_total=(6.0, 4.0), nuclear=(4.0, np.nan), solar=(np.nan, 5.0))
    assert contributions(data)["change"].to_dict() == {"nuclear": -4, "coal_total": -2, "solar": 5}


def test_contributions_keep_fossil_fuels_together_if_they_are_not_split():
    data = parts(total=(10.0, 9.0), fossil=(8.0, 5.0), wind=(2.0, 4.0))
    assert contributions(data)["change"].to_dict() == {"fossil": -3, "wind": 2}


def test_contributions_must_add_up():
    with pytest.raises(ValueError, match="do not add up"):
        contributions(parts(total=(10.0, 9.0), wind=(2.0, 4.0)))
    with pytest.raises(ValueError, match="no total"):
        contributions(parts(total=(10.0, np.nan), wind=(10.0, 4.0)))


def test_waterfall_refuses_incomplete_totals(monkeypatch):
    def incomplete(**filters):
        data = parts(total=(10.0, 9.0), wind=(10.0, 9.0))
        data.attrs["incomplete_short"] = "Fuel data is incomplete for DEU 2020."
        return data

    monkeypatch.setattr(service.query, "lookup", incomplete)
    with pytest.raises(ValueError, match="incomplete for DEU 2020"):
        service.get_statistics(**CHANGE, format="waterfall")


def test_countries_in_a_title():
    names = set(chart.schema.countries()["name"])
    assert chart._WITH_ARTICLE <= names
    expected = {
        "United States": "the United States",
        "The Philippines": "the Philippines",
        "Cook Islands (the)": "the Cook Islands",
        "Solomon Islands": "the Solomon Islands",
        "Germany": "Germany",
    }
    assert {name: chart._in_sentence(name) for name in expected} == expected


def test_changes_leave_out_the_bars_of_the_totals(monkeypatch):
    drawn, subtitles = [], []
    waterfall, canvas = chart._waterfall, chart._canvas
    monkeypatch.setattr(chart, "_waterfall", lambda *a, **k: drawn.append(a) or waterfall(*a, **k))
    monkeypatch.setattr(chart, "_canvas", lambda *texts: subtitles.append(texts[1]) or canvas(*texts))
    # The levels fall below zero, and so does the total change.
    data = parts(total=(100.0, 95.0), coal_total=(80.0, 60.0), solar=(20.0, 35.0))
    assert chart.draw_change(data, ["synthetic"], 2024, with_totals=False).startswith(b"\x89PNG")
    ((axes, ends, steps),) = drawn
    assert ends == [("Total change", -5, True)] and steps.to_dict() == {"Coal": -20, "Solar": 15}
    assert axes.get_ylim() == (-20, 0)
    assert "2024 provisional. Total: 100.0 in 2020, 95.0 in 2024" in subtitles[0]
    assert {"−20.0", "+15.0", "−5.0"} <= {text.get_text() for text in axes.texts}


def test_changes_through_the_service(both):
    assert service.get_statistics(**CHANGE, format="changes").startswith(b"\x89PNG")
