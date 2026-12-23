# IRENASTAT files

IRENA's terms prohibit automated access and limit free use to non-commercial purposes. energyalmanac
therefore neither downloads nor contains IRENA data. You export the files, and `load_irena` reads them:

```python
import energyalmanac as ea

ea.load_irena("capacity.csv", "generation.csv")
```

In a terminal: `energyalmanac import-irena capacity.csv generation.csv`.

**Not tested with a real export.** The loader is based on published code that reads such files and is
tested with synthetic ones only. It stops with an error on anything it does not know. If your file fails,
please open an issue with the message, but without the data.

## Export

1. Open [IRENASTAT](https://pxweb.irena.org/pxweb/en/IRENASTAT/) and choose a table by country/area under
   *Power Capacity and Generation*.
2. Select countries, technologies and years. Select **all grid connections**. A file with on-grid plants only
   is rejected, because its values would be too small.
3. Save the table as CSV with one row per value, or with one column per year.

## What the loader does

- **Columns:** `Country/area`, `Technology`, and `Year` or one column per year. `Grid connection` and
  `Data Type` are optional. A title above the header is allowed.
- **Metric:** taken from `Data Type` or the title. Capacity must be in MW and generation in GWh. A title
  without a unit is assumed to use these units.
- **Missing values:** empty cells, `..` and `-` become null, not zero.
- **Grid connections:** on-grid and off-grid plants are added. If only one is reported, it is used alone.
- **Hydro:** the sum of renewable and mixed hydropower. Pumped hydro stays separate.
- **Left out:** the parts of bioenergy, and fossil and other categories whose content is not verified. See
  [mapping_irena.csv](../energyalmanac/data/mapping_irena.csv).
- **Basis:** `net` for capacity, `mixed` for solar and renewables (AC and DC), `unknown` for generation.
- **Release:** the date of the newest file.

Unknown area names stop the import. The error lists them with suggestions, and you can assign them:

```python
ea.load_irena("capacity.csv", areas={"Congo (the)": "COG", "World": None})  # None skips an area
```

## Comparing with other sources

Ember takes much of its non-fossil capacity from IRENA. `compare` shows this as `shared_upstream`, and
agreement is then not independent confirmation.

The HTTP API and the MCP server over HTTP never serve IRENA data, because others could reach them. The local
MCP server and the Python functions do.

## Evidence for the format

| Fact | Source |
|---|---|
| Column names, technology labels, some area names, capacity in MW | [powerplantmatching](https://github.com/PyPSA/powerplantmatching) 0.9.1, `data.py` (MIT) |
| Title above the header, `..` for missing, MW and GWh | [360info analysis](https://360info-electricitytransition.pages.dev/) |
| `Data Type` column, `-` for missing | [Renewable Energy analysis](https://josemf95.github.io/renewable_energy/data.html) |
| Remaining area names | United Nations country names, not checked against IRENA |
