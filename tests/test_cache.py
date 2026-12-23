import json

import pytest

import energyalmanac as ea
from energyalmanac import cache


def test_update_stores_files_and_metadata(offline):
    assert ea.update("ember") == "2026-12-01"
    directory = cache.cache_dir() / "ember" / "2026-12-01"
    assert {path.name for path in directory.iterdir()} == {
        "data.parquet",
        "meta.json",
        "release_generation_yearly_global.csv",
        "release_generation_yearly_lower.csv",
    }
    meta = cache.read_meta("ember", "2026-12-01")
    assert all(len(digest) == 64 for digest in meta["sha256"].values())


def test_unchanged_files_add_no_release(ember):
    assert ea.update("ember") == "2026-12-01"
    assert cache.releases("ember") == ["2026-12-01"]


def test_changed_files_add_a_release_and_keep_the_old_one(ember, raw_dir):
    path = raw_dir / "release_generation_yearly_global.csv"
    path.write_text(path.read_text(encoding="utf-8").replace(",91.2,", ",99.9,"), encoding="utf-8")
    assert ea.update("ember") == "2026-12-01.2"
    assert cache.releases("ember") == ["2026-12-01", "2026-12-01.2"]

    query = {"country": "DEU", "metric": "capacity", "technology": "solar", "year": 2024}
    assert ea.get(**query)["value"].item() == 99.9
    assert ea.get(**query, release="2026-12-01")["value"].item() == 91.2


def test_failed_update_leaves_nothing_behind(offline, raw_dir):
    path = raw_dir / "release_generation_yearly_global.csv"
    path.write_text("Something else\n1\n", encoding="utf-8")
    with pytest.raises(ea.SourceFormatError):
        ea.update("ember")
    assert list((cache.cache_dir() / "ember").iterdir()) == []


def test_empty_cache_names_the_command(offline):
    with pytest.raises(ea.CacheEmptyError, match=r"energyalmanac\.update\('ember'\)"):
        ea.get()


def test_unknown_source_and_release(ember):
    with pytest.raises(ValueError, match="Available sources"):
        ea.update("iea")
    with pytest.raises(ValueError, match="Cached releases"):
        ea.get(release="1999-01-01")


def test_data_is_rebuilt_for_another_package_version(ember):
    directory = cache.cache_dir() / "ember" / "2026-12-01"
    meta = cache.read_meta("ember", "2026-12-01")
    meta["energyalmanac_version"] = "0.0.0"
    (directory / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (directory / "data.parquet").write_bytes(b"outdated")
    assert len(ea.get()) > 0
    assert cache.read_meta("ember", "2026-12-01")["energyalmanac_version"] == ea.__version__
