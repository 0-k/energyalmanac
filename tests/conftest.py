import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

import energyalmanac as ea
from energyalmanac import cache

FIXTURES = Path(__file__).parent / "fixtures"


def zip_eia(directory):
    with zipfile.ZipFile(directory / "INTL.zip", "w") as archive:
        archive.write(directory / "INTL.txt", "INTL.txt")


@pytest.fixture
def raw_dir(tmp_path):
    """A writable copy of the excerpts, with the EIA excerpt zipped like the original."""
    directory = tmp_path / "raw"
    shutil.copytree(FIXTURES, directory)
    zip_eia(directory)
    return directory


@pytest.fixture
def offline(tmp_path, raw_dir, monkeypatch):
    """An empty cache, and downloads that copy from ``raw_dir`` instead of using the network."""

    def copy_instead(url, path):
        shutil.copy(raw_dir / url.rsplit("/", 1)[1], path)
        return datetime(2026, 12, 1, tzinfo=timezone.utc)

    monkeypatch.setenv("ENERGYALMANAC_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(cache, "_download", copy_instead)


@pytest.fixture
def ember(offline):
    """A cache that holds the Ember excerpts."""
    ea.update("ember")


@pytest.fixture
def both(ember):
    """A cache that holds the Ember and EIA excerpts."""
    ea.update("eia")
