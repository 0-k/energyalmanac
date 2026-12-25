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
- **Nothing is calculated from an incomplete total.** Some totals leave out fuels without saying so. See
  [below](#incomplete-totals).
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

## Incomplete totals

Ember's data for Germany from 1985 to 1989 has only gas, so its "total" is 38.6 TWh in 1989 and 542.3 TWh in 1990.
energyalmanac looks for such totals. Values that depend on them are `NaN`, and `source_label` is
`Not calculated: incomplete fuel data`. Python gives a warning, the servers a `note`, and charts a line at the bottom.
The same applies to sums that energyalmanac adds, such as EIA's total. **Totals that the source reports stay as
they are**, but also give the warning. In a CSV file, a reported total has no such mark.

A missing technology counts if it is more than 2% of the total and one of these is true:

- The country had it in an earlier year.
- Fewer than 10% of the countries have a value in that year, but this country has one later.
- Several technologies of the country start in the same later year.

A single technology that starts later is not reported, because it is usually the first plant, such as coal in Sri
Lanka in 2011. Its size is estimated with the last value before the gap, or else the first one after it. This affects
(releases 2026-12-01 and 2026-12-18):

| Source | Countries and years |
|---|---|
| Ember | Germany 1985 to 1989, everything but gas. Colombia 2023, bioenergy. |
| EIA, capacity | 92 countries before 2000, because only the United States has wind, solar, bioenergy or geothermal then. For 60 of them the total is affected, for the others only renewables. United States 2025, bioenergy. |
| EIA, generation | Afghanistan 2025 and Panama 2024 to 2025, coal. Kazakhstan and Kosovo 2025, wind and solar. Namibia 1990 to 1994 and Palestine 1997 to 1999, fossil fuels. |

## Checks

On the full files (release 2026-12-01), emission intensity equals Ember's own column in all 42,279 cases within its
rounding. Generation and emission shares differ from Ember's by at most 0.05 percentage points where the total is at
least 1 TWh or 1 Mt. For smaller totals the difference can be larger, because Ember divides values that are not
rounded.

Not offered, because they need further data or assumptions: figures per person or per GDP, combustion CO2, plant
efficiency, and emissions per kWh consumed.
