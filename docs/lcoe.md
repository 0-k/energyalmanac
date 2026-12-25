# Levelised costs of electricity (LCOE)

```python
ea.lcoe("DEU", "gas")                      # all gas plants
ea.lcoe(["DEU", "FRA"], "onwind")
```

The values also come from the MCP tool `get_lcoe` and the HTTP path `/lcoe`, as JSON, CSV or a chart.
The format `waterfall` draws the cost parts of a single plant. If they differ from the total, the chart has a step
"Not itemised".

**Source:** NEA (2026), *The Costs of Generating Electricity 2025*, OECD Publishing, Paris,
<https://doi.org/10.82155/gg37-nc83>, written with EPRI. The licence is CC-BY-4.0, except for third-party material.
It requires this text for adaptations, so keep it with the data:

> This is an adaptation of an original work by the OECD. The opinions expressed and arguments employed in this
> adaptation should not be reported as representing the official views of the OECD or of its Member countries.

## What a value means

LCOE is the constant price per MWh at which a new plant breaks even. It is a model result, not a statistic or a
market price. That is why it has its own function, and `get` and `compare` do not know it.

| Assumption | Value |
|---|---|
| Discount rate | 5% real, for all countries and technologies |
| Carbon price | 50 USD/t CO2, also where there is none |
| Capacity factor | 85% for nuclear, coal, CCGT and geothermal, 75% for biomass, 10% for OCGT and engines, by country for wind, solar and reservoir hydro |
| Reference year | Estimates for 2025 |
| Price year | **Not stated in the report**, so we do not adjust for inflation |
| Not included | Grid connection, system costs, taxes and subsidies |

## Columns

- `value` is the total, and `investment`, `decommissioning`, `fuel`, `om_fixed`, `om_variable` and `carbon` are its
  parts, all in USD/MWh. A part that the report does not list is `NaN`.
- `overnight_cost` is in USD/kW and `lifetime` in years. `capacity_factor` and `discount_rate` are fractions.
- `design` tells apart several plants of one technology in a country, such as two reactor types.
- `measure` is `lcoe`, or `lcos` for storage. Storage costs leave out charging, so do not compare them with LCOE.
- `source_table` is the table in the report.

Technologies are in [lcoe_technologies.csv](../energyalmanac/data/lcoe_technologies.csv). `group` links them to the
technologies of the statistics, so `gas` or `renewables` work as filters too. Batteries, solar with batteries and
hydrogen belong to no group.

## Limits

- **Countries are not independent.** EPRI's US estimates were scaled by country factors, and countries then checked
  or changed them. Many values are therefore similar or identical.
- **Not every country has every technology.** Poland, for example, has no coal or gas values.
- **Capacity factors decide a lot.** CCGT and coal plants often run far less than 85% of the time, which makes them
  more expensive per MWh.
- **It is one snapshot.** There is no time series, and other studies, such as those of IRENA, use other
  assumptions.

## How the table was made

The values were extracted from the text of the PDF, tables 3.2 to 3.26, on 2026-12-23. The tests check that:

- the parts add up to the total. For solar and batteries they differ by up to 2%, because the report corrects the
  total for degradation;
- the number of countries, minimum, mean, median and maximum agree with the report's own summary (table 1.2) to
  1 USD/MWh, for 15 of the 23 technologies.

The other eight do not agree fully, because the report's summary differs from its detailed tables. We use the
detailed tables.

| Technology | Difference |
|---|---|
| Near-term nuclear, hydrogen OCGT | The summary counts 15 countries, the detailed table lists 14 |
| Coal, gas and biomass with CCUS | The median is higher in the summary, by about 11, 3 and 14 USD/MWh. The detailed tables leave out transport and storage of carbon, which may be the reason |
| Pumped storage | The highest value is 114 USD/MWh in the summary and 97 in the table |
| Solar PV, solar PV with battery | Mean and median differ by 1 to 2 USD/MWh |
