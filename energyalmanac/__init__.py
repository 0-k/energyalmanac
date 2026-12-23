"""National electricity statistics from several public sources in one tidy schema.

Example::

    import energyalmanac as ea

    ea.update("ember")   # download once; the only function that uses the network
    ea.get(country="DEU", metric="capacity", technology="solar", year=range(2015, 2025))
    ea.profile("DEU", 2024)
"""

from ._version import __version__
from .cache import CacheEmptyError, update
from .checks import check
from .query import get, profile, sources
from .schema import SchemaError
from .sources.ember import SourceFormatError

__all__ = [
    "CacheEmptyError",
    "SchemaError",
    "SourceFormatError",
    "__version__",
    "check",
    "get",
    "profile",
    "sources",
    "update",
]
