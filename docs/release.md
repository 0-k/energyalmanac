# Release checklist

Only Martin publishes. Nothing here runs automatically.

1. Decide on the name (see the open decisions in the [design document](design.md)).
2. Test `load_irena` with a real IRENASTAT export, or describe it as experimental in the release notes.
3. Publish energyunits on PyPI.
4. In `pyproject.toml`, replace the Git reference with `energyunits>=0.3` (or the published version). PyPI
   rejects direct Git references.
5. Set the version in `energyalmanac/_version.py` and add version and date to `CITATION.cff`.
6. Update the installation section of the README.
7. Run `pytest`, `pytest -m live` and the notebook, then build with `python -m build`.
8. Upload to PyPI and create the GitHub release.
9. Optional: a Parquet snapshot on Zenodo, with Ember and EIA data only.

Later steps for the MCP server are milestone M6 in the design document.
