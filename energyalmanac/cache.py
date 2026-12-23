"""Local cache of downloaded releases.

Layout: ``<cache>/<source>/<release>/`` with the raw files, ``data.parquet`` and ``meta.json``.
Older releases are kept, so that results can be reproduced.
"""

import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

import pandas as pd
import platformdirs
import requests

from ._version import __version__
from .sources import eia, ember

_SOURCES = {module.SOURCE: module for module in (ember, eia)}
_TIMEOUT_SECONDS = 120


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


def update(source: str) -> str:
    """Download the current release of ``source`` and add it to the cache.

    This is the only function that uses the network. A release is named after the date the source
    last changed its files, or after today if the source does not say. Nothing is added if the
    files are identical to a cached release.

    Returns:
        The name of the release, e.g. ``"2026-12-01"``.
    """
    if source not in _SOURCES:
        raise ValueError(f"Unknown source {source!r}. Available sources: {sorted(_SOURCES)}")
    module = _SOURCES[source]
    source_dir = cache_dir() / source
    source_dir.mkdir(parents=True, exist_ok=True)

    # Build the release in a temporary directory, so that a failure never leaves half a release.
    with tempfile.TemporaryDirectory(dir=source_dir, prefix=".download-") as temporary:
        directory = Path(temporary) / "release"
        directory.mkdir()
        retrieved = datetime.now(timezone.utc)
        modified = [_download(url, directory / name) for name, url in module.FILES.items()]
        hashes = {name: _sha256(directory / name) for name in module.FILES}
        for release in releases(source):
            if read_meta(source, release)["sha256"] == hashes:
                return release

        known = [time for time in modified if time is not None]
        date = max(known) if known else retrieved
        release = _new_release_name(source, date.strftime("%Y-%m-%d"))
        meta = {
            "source": source,
            "release": release,
            "retrieved": retrieved.isoformat(timespec="seconds"),
            "urls": module.FILES,
            "sha256": hashes,
        }
        _build(module, directory, meta)
        shutil.move(directory, source_dir / release)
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
    """Statistics of a cached release, by default the latest."""
    available = releases(source)
    if not available:
        raise CacheEmptyError(
            f"No data for {source!r} yet. Download it with: energyalmanac.update({source!r})"
        )
    release = available[-1] if release is None else release
    if release not in available:
        raise ValueError(f"Unknown release {release!r} of {source!r}. Cached releases: {available}")
    directory = cache_dir() / source / release
    meta = read_meta(source, release)
    if meta["energyalmanac_version"] != __version__:
        # The mapping may have changed since the release was cached.
        _build(_SOURCES[source], directory, meta)
    return _read_parquet(directory / "data.parquet", (directory / "data.parquet").stat().st_mtime_ns).copy()


@lru_cache(maxsize=4)
def _read_parquet(path: Path, modified: int) -> pd.DataFrame:
    return pd.read_parquet(path)
