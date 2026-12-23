"""Every check has a table that passes and one that fails. All values here are synthetic."""

import pandas as pd
import pytest

import energyalmanac as ea
from energyalmanac import checks, schema


def table(rows):
    """A valid table from rows of (year, metric, technology, value) for one country."""
    basis = {"capacity": "unknown", "generation": "unknown", "emissions": "unknown"}
    records = [
        ["DEU", year, metric, technology, value, schema.UNITS[metric], "ember", "synthetic", "synthetic"]
        + [basis[metric], "unknown"]
        for year, metric, technology, value in rows
    ]
    return schema.validate(pd.DataFrame(records, columns=schema.COLUMNS).astype({"value": float}))


def fleet(technology, capacity, generation, previous=None, total=100, year=2020):
    rows = [
        (year, "capacity", technology, capacity),
        (year, "generation", technology, generation),
        (year, "generation", "total", total),
        # Another technology with capacity, so that the year counts as covered by the source.
        (year, "capacity", "bioenergy", 1),
    ]
    if previous is not None:
        rows.append((year - 1, "capacity", technology, previous))
    return table(rows)


def names(data):
    return checks.run(data)["check"].tolist()


def test_plausible_table_has_no_findings():
    findings = checks.run(fleet("solar", 50, 45, previous=45))
    assert findings.empty
    assert list(findings.columns) == checks.COLUMNS


def test_negative_value():
    assert names(table([(2020, "emissions", "gas", 0)])) == []
    findings = checks.run(table([(2020, "emissions", "gas", -1)]))
    assert findings["check"].tolist() == ["negative_value"]
    assert findings["severity"].tolist() == ["error"]


def test_negative_pumped_storage_is_allowed_for_generation_only():
    assert names(table([(2020, "generation", "pumped_storage", -2)])) == []
    assert names(table([(2020, "capacity", "pumped_storage", -2)])) == ["negative_value"]


def test_capacity_factor():
    # 1 GW can generate at most 8.76 TWh.
    assert names(fleet("other_fossil", 1, 8.7)) == []
    findings = checks.run(fleet("other_fossil", 1, 8.8))
    assert findings["check"].tolist() == ["capacity_factor"]
    assert findings["value"].item() == pytest.approx(8.8 / 8.76)


def test_capacity_factor_uses_the_average_of_two_year_ends():
    assert names(fleet("other_fossil", 1, 10, previous=2)) == ["capacity_fall"]
    assert names(fleet("other_fossil", 3, 20, previous=1)) == ["capacity_factor"]


def test_capacity_factor_ignores_tiny_fleets():
    assert names(fleet("other_fossil", 0.05, 0.9)) == []


@pytest.mark.parametrize(
    "technology, generation, expected",
    [
        ("solar", 1.0, []),
        ("solar", 4.0, ["typical_capacity_factor"]),
        ("solar", 0.1, ["typical_capacity_factor"]),
        ("nuclear", 7.0, []),
        ("nuclear", 2.0, ["typical_capacity_factor"]),
        ("gas", 0.1, []),  # reserves may run rarely
        ("solar", 9.0, ["capacity_factor"]),  # not reported twice
    ],
)
def test_typical_capacity_factor(technology, generation, expected):
    assert names(fleet(technology, 1, generation)) == expected


@pytest.mark.parametrize(
    "capacity, previous, generation, expected",
    [
        (1, None, 5, []),
        (0, None, 0, []),
        (0, None, 5, ["missing_capacity"]),
        (None, None, 5, ["missing_capacity"]),
        (0, 0.09, 5, []),  # closed during the year, too small for the other checks
        (0, None, 0.05, []),  # below 0.1 TWh
        (0, None, 0.5, []),  # below 1% of the total
    ],
)
def test_missing_capacity(capacity, previous, generation, expected):
    assert names(fleet("other_fossil", capacity, generation, previous=previous)) == expected


def test_missing_capacity_skips_years_without_any_capacity():
    data = table(
        [
            (1995, "capacity", "gas", None),
            (1995, "generation", "gas", 50),
            (1995, "generation", "total", 100),
        ]
    )
    assert names(data) == []


def test_capacity_checks_skip_aggregates():
    rows = [(2020, "generation", "total", 100)]
    for technology in ("fossil", "gas"):
        rows += [(2020, "capacity", technology, 1), (2020, "generation", technology, 20)]
    assert checks.run(table(rows))["technology"].tolist() == ["gas"]


@pytest.mark.parametrize(
    "parts, whole, expected",
    [
        ({"hard_coal": 4, "lignite": 6}, 10, []),
        ({"hard_coal": 4, "lignite": 6}, 10.2, ["sum_of_parts"]),
        ({"hard_coal": 0.003, "lignite": 0.003}, 0.007, []),  # rounding
        ({"hard_coal": 4}, 10, []),  # incomplete
        ({"hard_coal": 4, "lignite": None}, 10, []),  # incomplete
    ],
)
def test_sum_of_parts(parts, whole, expected):
    rows = [(2020, "generation", code, value) for code, value in {**parts, "coal_total": whole}.items()]
    assert names(table(rows)) == expected


@pytest.mark.parametrize(
    "previous, capacity, expected",
    [(10, 9, []), (10, 7, ["capacity_fall"]), (7, 10, []), (0.1, 0.05, [])],
)
def test_capacity_fall(previous, capacity, expected):
    findings = checks.run(fleet("other_fossil", capacity, 2, previous=previous))
    assert findings["check"].tolist() == expected
    assert set(findings["severity"]) <= {"info"}


def test_most_severe_findings_come_first():
    data = pd.concat([fleet("other_fossil", 1, 20, previous=2), table([(2020, "emissions", "gas", -1)])])
    assert checks.run(data)["severity"].tolist() == ["error", "warning", "info"]


def test_thresholds_name_known_technologies():
    known = set(schema.technologies()["code"])
    assert set(checks.thresholds()["capacity_factor"]["typical"]) <= known


def test_check_filters_by_country_and_year(ember):
    # Real excerpt: Ember reports no capacity for Kenyan geothermal and for Sri Lanka in 2024.
    kenya = ea.check(country="KEN", year=2024)
    assert "other_renewables" in set(kenya.loc[kenya["check"] == "missing_capacity", "technology"])
    assert set(kenya["country"]) == {"KEN"} and set(kenya["year"]) == {2024}
    assert set(ea.check(year=2024)["country"]) == {"KEN", "LKA", "USA"}
    assert ea.check("DEU", 2024).empty
    with pytest.raises(ValueError, match="Did you mean 'KEN'"):
        ea.check(country="Kenya")
    with pytest.raises(TypeError, match="one source"):
        ea.check(source=["ember"])


def test_check_does_not_change_the_data(ember):
    before = ea.get()
    ea.check()
    pd.testing.assert_frame_equal(before, ea.get())
