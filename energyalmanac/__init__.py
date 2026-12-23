"""National electricity statistics from several public sources in one tidy schema.

Example::

    import energyalmanac as ea

    ea.update("ember")   # download once; the only function that uses the network
    ea.get(country="DEU", metric="capacity", technology="solar", year=range(2015, 2025))
    ea.profile("DEU", 2024)
"""

from ._version import __version__
from .cache import CacheEmptyError, load_irena, update
from .checks import check
from .comparison import compare
from .costs import lcoe
from .query import get, profile, sources
from .schema import SchemaError
from .sources import SourceFormatError

__all__ = [
    "CacheEmptyError",
    "SchemaError",
    "SourceFormatError",
    "__version__",
    "check",
    "compare",
    "get",
    "lcoe",
    "load_irena",
    "profile",
    "sources",
    "update",
]
