# Calculated figures

energyalmanac calculates these figures from the statistics of one source. Request them like a metric:

```python
ea.get(country="DEU", metric="emission_intensity", technology="total", year=2024)
```

They also work in the MCP server, the HTTP API, CSV files and charts. Every row has the status `derived`, and
`source_label` holds the formula, so they never look like reported values. They are only returned on request.

| Figure | Unit | Formula |
|---|---|---|
| `emission_intensity` | g/kWh | emissions / generation, in total or by technology |
| `capacity_factor` | % | generation / (average capacity × hours of the year) |
| `full_load_hours` | h | generation / average capacity |
| `capacity_share`, `generation_share`, `emissions_share` | % | technology / total |
| `capacity_change`, `generation_change`, `emissions_change` | % | change from the previous year |
| `capacity_growth`, `generation_growth`, `emissions_growth` | % | average yearly growth from the first to the last requested year, which you have to give |
| `capacity_added` | GW | capacity − capacity of the previous year |
| `import_share` | % | net imports / demand |
| `emissions_volume_effect` | Mt | change in generation × average intensity of both years |
| `emissions_intensity_effect` | Mt | change in intensity × average generation of both years |
| `capacity_country_share`, `generation_country_share`, `emissions_country_share` | % | country / sum of the requested countries |
| `generation_concentration` | none | sum of the squared shares of nine technologies |

For the renewable, fossil and low-carbon share, use a share with the technology `renewables`, `fossil` or
`low_carbon`. Low-carbon is renewables and nuclear. For a ranking, use `top`:

```python
ea.get(metric="capacity", technology="solar", year=2024, top=10)
```

## What to watch out for

- **A missing input gives a missing result.** This includes the first year of a change and a zero in the
  denominator.
- **Emission intensity is lifecycle CO2e**, and only Ember has it. It covers generation in the country, not imports.
- **Capacity is a year-end value.** Capacity factors and full-load hours therefore use the average of the last two
  year-ends. They still mislead if a plant opened or closed during the year: Germany's nuclear plants closed in
  April 2023.
- **Capacity factors above 100% are left out.** They occur if a source's generation includes plants that its
  capacity leaves out. This affects 1,238 of 33,945 values from Ember (release 2026-12-01), mostly in small groups
  such as other fossil fuels. A plausible value can have the same problem.
- **EIA has fossil capacity only as a total**, so there are no capacity factors for coal or gas from EIA.
- **Net capacity added hides retirements.** It is negative if more capacity closed than opened.
- **Pumped storage is left out**, because it is not part of the total. Ember's total does not contain it either.
- **Import share is negative for net exporters.** Ember carries net imports forward for 2025 where data is missing
  and assumes zero where there is none, and its files do not mark these values.
- **Sources define bioenergy and waste differently**, so do not compare their shares without `compare`.
- **The country share is missing if one of the countries has no value.** Name all countries of the group.
- **The two effects explain a change in emissions by arithmetic**, not by cause. They add up to the change. The
  intensity effect is mostly the mix of technologies.
- **The latest year is provisional.**

## Checks

On the full files (release 2026-12-01), emission intensity equals Ember's own column in all 42,279 cases within its
rounding. Generation and emission shares differ from Ember's by at most 0.05 percentage points where the total is at
least 1 TWh or 1 Mt. For smaller totals the difference can be larger, because Ember divides values that are not
rounded.

Not offered, because they need further data or assumptions: figures per person or per GDP, combustion CO2, plant
efficiency, and emissions per kWh consumed.
