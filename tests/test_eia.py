import math

import pytest
from conftest import zip_eia

from energyalmanac import schema
from energyalmanac.sources import SourceFormatError, eia


@pytest.fixture
def data(raw_dir):
    return eia.load(raw_dir, "2026-12-18")


@pytest.fixture
def values(data):
    return data.set_index(["country", "year", "metric", "technology"])["value"]


def load_changed(raw_dir, old, new):
    path = raw_dir / "INTL.txt"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")
    zip_eia(raw_dir)
    return eia.load(raw_dir, "2026-12-18")


def test_values_match_the_file(values):
    assert values["DEU", 2024, "capacity", "solar"] == pytest.approx(91.204)
    assert values["DEU", 2024, "generation", "coal_total"] == pytest.approx(106.333)
    assert values["DEU", 2024, "generation", "pumped_storage"] < 0


def test_kosovo_is_mapped_and_the_world_is_dropped(data):
    assert set(data["country"]) == {"DEU", "KEN", "LKA", "USA", "ZAF", "XKX"}


def test_fossil_capacity_is_not_split(data):
    fossil = {"coal_total", "gas", "oil", "other", "other_fossil"}
    assert not fossil & set(data.loc[data["metric"] == "capacity", "technology"])
    assert fossil <= set(data.loc[data["metric"] == "generation", "technology"])


def test_total_is_derived_without_pumped_storage(data, values):
    totals = data[data["technology"] == "total"]
    assert set(totals["status"]) == {"derived"}
    parts = [values["DEU", 2024, "capacity", code] for code in ("fossil", "nuclear", "renewables")]
    assert values["DEU", 2024, "capacity", "total"] == pytest.approx(sum(parts))


def test_reported_aggregates_are_not_replaced(data):
    reported = data[data["technology"].isin(["fossil", "renewables"])]
    assert set(reported["status"]) == {"unknown"}


def test_basis(data):
    assert set(data.loc[data["metric"] == "generation", "basis"]) == {"net"}
    assert set(data.loc[data["metric"] == "capacity", "basis"]) == {"unknown"}


@pytest.mark.parametrize("code", ["NA", "--", "ie"])
def test_missing_codes_become_null(raw_dir, code):
    data = load_changed(raw_dir, '["2024",91.204]', f'["2024","{code}"]')
    values = data.set_index(["country", "year", "metric", "technology"])["value"]
    assert math.isnan(values["DEU", 2024, "capacity", "solar"])


@pytest.mark.parametrize(
    "old, new, message",
    [
        ('["2024",91.204]', '["2024","secret"]', "Unknown value 'secret'"),
        ("INTL.116-7-DEU-MK.A", "INTL.999-7-DEU-MK.A", "product 999"),
        ("Solar electricity installed", "Lunar electricity installed", "was 'Solar electricity'"),
        ('"million kilowatts"', '"kilowatts"', "in kilowatts"),
        ("-KEN-", "-ZZZ-", "area 'ZZZ'"),
        ("INTL.82-", "INTL.4082-", "4082"),
    ],
)
def test_changed_format_raises(raw_dir, old, new, message):
    with pytest.raises(SourceFormatError, match=message):
        load_changed(raw_dir, old, new)


def test_dropped_product_raises(raw_dir):
    path = raw_dir / "INTL.txt"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(line for line in lines if "INTL.82-" not in line), encoding="utf-8")
    zip_eia(raw_dir)
    with pytest.raises(SourceFormatError, match="no longer in the file"):
        eia.load(raw_dir, "2026-12-18")


def test_mapping_files_are_consistent():
    mapping = schema.mapping("eia")
    assert mapping["product"].is_unique
    used = mapping.loc[mapping["code"] != "", "code"]
    assert used.is_unique and set(used) <= set(schema.technologies()["code"])
    areas = schema.areas("eia")
    assert areas["area"].is_unique
    assert set(areas["country"]) - {""} <= set(schema.countries()["country"])
