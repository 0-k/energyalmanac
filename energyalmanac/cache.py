"""Local cache of downloaded releases.

Layout: ``<cache>/<source>/<release>/`` with the raw files, ``data.parquet`` and ``meta.json``.
Older releases are kept, so that results can be reproduced.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

import pandas as pd
import platformdirs
import requests

from . import completeness, schema
from ._version import __version__
from .sources import eia, ember, irena

_SOURCES = {module.SOURCE: module for module in (ember, eia, irena)}
_TIMEOUT_SECONDS = 120

#: Sources that :func:`update` can download.
DOWNLOADABLE = [name for name, module in _SOURCES.items() if module.FILES]


class CacheEmptyError(RuntimeError):
    """No downloaded data is available for a source."""


def cache_dir() -> Path:
    """Cache directory: ``ENERGYALMANAC_CACHE_DIR`` or the platform's user cache directory."""
    override = os.environ.get("ENERGYALMANAC_CACHE_DIR")
    return Path(override) if override else Path(platformdirs.user_cache_dir("energyalmanac", appauthor=False))


def _download(url: str, path: Path) -> Optional[datetime]:
    """Download ``url`` to ``path`` and return its Last-Modified time, if the server sends one."""
    with requests.get(url, stream=True, timeout=_TIMEOUT_SECONDS) as response:
        response.raise_for_status()
        with open(path, "wb") as file:
            for chunk in response.iter_content(chunk_size=1 << 20):
                file.write(chunk)
        last_modified = response.headers.get("Last-Modified")
    return parsedate_to_datetime(last_modified) if last_modified else None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def update(source: str, max_age_days: Optional[float] = None) -> str:
    """Download the current release of ``source`` and add it to the cache.

    This is the only function that uses the network. A release is named after the date the source
    last changed its files, or after today if the source does not say. Nothing is added if the
    files are identical to a cached release.

    Args:
        source: ``"ember"`` or ``"eia"``.
        max_age_days: Do nothing if the last successful update of the source was less than this many
            days ago, e.g. to call this at the start of a script. The default always downloads.

    Returns:
        The name of the release, e.g. ``"2026-12-01"``.
    """
    if source not in DOWNLOADABLE:
        hint = " Use load_irena with files that you downloaded." if source == irena.SOURCE else ""
        raise ValueError(f"Cannot download {source!r}. Available sources: {DOWNLOADABLE}.{hint}")
    module = _SOURCES[source]
    checked = cache_dir() / source / "last_update.txt"
    if max_age_days is not None and releases(source) and checked.exists():
        age = datetime.now(timezone.utc) - datetime.fromisoformat(checked.read_text(encoding="utf-8"))
        if age < timedelta(days=max_age_days):
            return releases(source)[-1]

    def fetch(directory: Path) -> Optional[datetime]:
        modified = [_download(url, directory / name) for name, url in module.FILES.items()]
        return max((date for date in modified if date is not None), default=None)

    release = _add_release(module, fetch, urls=module.FILES)
    checked.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    return release


def keep_updated(days: float) -> None:
    """Update all downloadable sources in the background, now and whenever they are ``days`` old.

    Only the servers use this, and only if their user asks for it. After an error, such as a missing
    connection, the cached data stays in use and the next attempt follows a day later.
    """

    def run():
        while True:
            for source in DOWNLOADABLE:
                try:
                    update(source, max_age_days=days)
                except Exception as error:  # A server must go on with the data it has.
                    print(f"Could not update {source}: {error}", file=sys.stderr)
            time.sleep(24 * 60 * 60)

    threading.Thread(target=run, daemon=True, name="energyalmanac-update").start()


def load_irena(*paths, areas: Optional[dict] = None) -> str:
    """Add IRENASTAT files that you downloaded to the cache as one release.

    Args:
        paths: One or more CSV files, for example one with capacity and one with generation.
        areas: ISO codes of area names that energyalmanac does not know, or ``None`` to skip an
            area, e.g. ``{"World": None}``.

    IRENA does not allow automated access, so nothing is downloaded. ``docs/irena.md`` describes how
    to export the files. The release is named after the date of the newest file.

    Returns:
        The name of the release, e.g. ``"2026-07-15"``.
    """
    paths = [Path(path) for path in paths]
    if not paths:
        raise TypeError("load_irena needs at least one file")
    areas = dict(areas or {})
    unknown = sorted({code for code in areas.values() if code} - set(schema.countries()["country"]))
    if unknown:
        raise ValueError(f"Unknown country codes in areas: {unknown}")

    def fetch(directory: Path) -> datetime:
        for number, path in enumerate(paths, start=1):
            shutil.copyfile(path, directory / f"{number}-{path.stem}.csv")
        if areas:
            text = json.dumps(areas, indent=2, sort_keys=True, ensure_ascii=False)
            (directory / irena.AREAS_FILE).write_text(text, encoding="utf-8")
        return datetime.fromtimestamp(max(path.stat().st_mtime for path in paths), timezone.utc)

    return _add_release(irena, fetch, files=[path.name for path in paths])


def _add_release(module, fetch, **details) -> str:
    """Let ``fetch`` put the raw files into a directory, and cache them unless they are known."""
    source = module.SOURCE
    source_dir = cache_dir() / source
    source_dir.mkdir(parents=True, exist_ok=True)

    # Build the release in a temporary directory, so that a failure never leaves half a release.
    with tempfile.TemporaryDirectory(dir=source_dir, prefix=".download-") as temporary:
        directory = Path(temporary) / "release"
        directory.mkdir()
        retrieved = datetime.now(timezone.utc)
        date = fetch(directory) or retrieved
        hashes = {path.name: _sha256(path) for path in sorted(directory.iterdir())}
        for release in releases(source):
            if read_meta(source, release)["sha256"] == hashes:
                return release

        release = _new_release_name(source, date.strftime("%Y-%m-%d"))
        meta = {
            "source": source,
            "release": release,
            "retrieved": retrieved.isoformat(timespec="seconds"),
            **details,
            "sha256": hashes,
        }
        _build(module, directory, meta)
        # Unlike shutil.move, this fails if another process has just added the same release.
        directory.rename(source_dir / release)
    return release


def _new_release_name(source: str, date: str) -> str:
    """``date``, or ``date.2``, ``date.3``... if different files were already published that day."""
    existing = releases(source)
    name, number = date, 2
    while name in existing:
        name, number = f"{date}.{number}", number + 1
    return name


def _build(module, directory: Path, meta: dict) -> None:
    """Convert the raw files in ``directory`` to ``data.parquet`` and write ``meta.json``."""
    module.load(directory, meta["release"]).to_parquet(directory / "data.parquet", index=False)
    meta["energyalmanac_version"] = __version__
    (directory / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def releases(source: str) -> list:
    """Cached releases of ``source``, oldest first."""
    found = [path.parent.name for path in (cache_dir() / source).glob("[0-9]*/meta.json")]
    return sorted(found, key=_release_key)


def _release_key(release: str) -> tuple:
    date, _, number = release.partition(".")
    return date, int(number or 1)


def read_meta(source: str, release: str) -> dict:
    """Metadata of a cached release: URLs, retrieval time and file hashes."""
    return json.loads((cache_dir() / source / release / "meta.json").read_text(encoding="utf-8"))


def read(source: str, release: Optional[str] = None) -> pd.DataFrame:
    """Statistics of a cached release, by default the latest. The table is shared, so never change it."""
    path = _table_path(source, release)
    return _read_parquet(path, path.stat().st_mtime_ns)


def read_incomplete(source: str, release: Optional[str] = None) -> pd.DataFrame:
    """The totals of a cached release that rest on incomplete fuel data. Shared like in :func:`read`."""
    path = _table_path(source, release)
    return _find_incomplete(path, path.stat().st_mtime_ns)


def _table_path(source: str, release: Optional[str]) -> Path:
    available = releases(source)
    if not available:
        how = (
            "Download it with: energyalmanac.update" if source in DOWNLOADABLE else "See energyalmanac.load_"
        )
        how += f"({source!r})" if source in DOWNLOADABLE else source
        raise CacheEmptyError(f"No data for {source!r} yet. {how}")
    release = available[-1] if release is None else release
    if release not in available:
        raise ValueError(f"Unknown release {release!r} of {source!r}. Cached releases: {available}")
    directory = cache_dir() / source / release
    meta = read_meta(source, release)
    if meta["energyalmanac_version"] != __version__:
        # The mapping may have changed since the release was cached.
        _build(_SOURCES[source], directory, meta)
    return directory / "data.parquet"


@lru_cache(maxsize=4)
def _read_parquet(path: Path, modified: int) -> pd.DataFrame:
    return pd.read_parquet(path)


@lru_cache(maxsize=4)
def _find_incomplete(path: Path, modified: int) -> pd.DataFrame:
    return completeness.find(_read_parquet(path, modified))
