"""One module per source, each with ``SOURCE``, ``FILES`` and ``load(directory, release)``."""


class SourceFormatError(ValueError):
    """A source file does not look like the format this version was written for."""
