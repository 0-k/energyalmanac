"""CSV files and charts of the servers."""

import io

import numpy as np
import pandas as pd
import pytest

from energyalmanac import chart, service

GERMANY = {"country": "DEU", "metric": "generation", "year": 2024}


def image_text(monkeypatch, **filters):
    """All text in a chart."""
    figures = []
    texts = chart._texts

    def keep(figure, *args):
        texts(figure, *args)
        figures.append(figure)

    monkeypatch.setattr(chart, "_texts", keep)
    assert service.get_statistics(**filters, format="chart").startswith(b"\x89PNG")
    (figure,) = figures
    (axes,) = figure.axes
    names = [label.get_text() for label in axes.get_yticklabels()]
    return "\n".join([text.get_text() for text in [*figure.texts, *axes.texts]] + names)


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
    heights = sorted(text.xyann[1] for text in axes.texts)
    assert min(np.diff(heights)) > 6 and heights[-1] <= 100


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
