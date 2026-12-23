# Plausibility checks

`check` flags values that deserve a closer look. It never changes data, and a finding is not proof
of an error. Thresholds are in
[thresholds.toml](../energyalmanac/data/thresholds.toml).

| Check | Rule | Severity | Findings 2024 | Findings all years |
|---|---|---|---:|---:|
| `negative_value` | Value below zero, except pumped-storage generation | error | 0 | 0 |
| `capacity_factor` | Capacity factor above 1, for at least 0.1 GW | warning | 15 | 704 |
| `typical_capacity_factor` | Outside the typical range of the technology, for at least 0.1 GW | warning | 18 | 154 |
| `missing_capacity` | No capacity, but more than 0.1 TWh and 1% of the country's generation | warning | 34 | 945 |
| `sum_of_parts` | A complete set of parts differs from the reported sum by more than 1% and 0.01 units | warning | 0 | 0 |
| `capacity_fall` | Capacity falls by more than 20% and 0.1 GW in one year | info | 13 | 143 |
| **Total** | | | **80** | **1,946** |

Counts are for all 209 countries in Ember's release of 2026-12-01.

## How to read the findings

- **One year is short enough to read; all years are not.** Problems usually persist, so the same
  country and technology appear again every year. Filter by country or by year.
- **Capacity is the average of two year-ends** where both exist. A plant that closed during the year
  is therefore not reported as missing capacity.
- **Aggregates are not checked again.** Capacity checks run on the most detailed technologies for
  which the source has capacity.
- **Years without any capacity in the source are skipped** by `missing_capacity`. For Ember, these
  are the years before 2000.
- **`capacity_fall` often shows real closures**, such as German nuclear in 2023 or British coal in
  2024. That is why it is only `info`.

## Why these thresholds

- **0.1 GW:** Ember rounds capacity to 0.01 GW, so the capacity factor of a very small fleet is
  mostly rounding. Without this limit, `capacity_factor` has 1,021 findings instead of 704.
- **0.1 TWh and 1%:** without a limit, `missing_capacity` would list every rounding remainder. The
  limits hide gaps in very small power systems.
- **0.01 units in `sum_of_parts`:** the parts are rounded to 0.001. For very small values, rounding
  alone exceeds 1%.
- **Typical ranges are judgements**, not physical limits. For example, 95% of all solar values are
  below 0.33 for fleets of at least 0.5 GW, and the limit is 0.35.

## Known causes of capacity factors above 1 in Ember

- Capacity from Global Energy Monitor only covers coal and gas plants above 50 MW.
- Co-firing capacity is counted as gas, which leaves other fossil and bioenergy too small.
- Gross generation divided by net capacity pushes nuclear slightly above 1.

The efficiency check from the design document is deferred, because no source provides combustion CO2.
