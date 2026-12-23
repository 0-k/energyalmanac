# Comparing sources

`compare` returns one row per country, year, metric and technology for each pair of sources.

- **Level:** without a `technology` filter, it uses the most detailed technologies that both sources
  report. For Ember and EIA, that is coal, gas and other fossil for generation, but only total
  `fossil` for capacity.
- **`agrees`:** the values differ by at most 1%, or by at most 0.05 GW, TWh or Mt.
- **`comparable`** is `False` if the definitions are known to differ, for example because of waste.
- **`shared_upstream`** names common origins. Agreement is then not independent confirmation.
- **`reasons`** are possible causes, not proven ones. Each cause must fit the direction and the size of
  the difference. Otherwise the difference is `unexplained`, which is a valid result.

## Causes

| Code | Assigned when |
|---|---|
| `category_scope` | The source that counts waste in this category is higher, by at most half of the higher value. The difference must fit into the category where the other source counts waste, and that category must differ the other way. |
| `different_vintage` | One source takes the value from the other, the difference is in the last 3 years of data, and the 5 years before agree. One of the values is then probably older or estimated. |
| `emissions_scope` | One source reports combustion CO2 and the other lifecycle CO2e. |
| `gross_net` | Generation: the net value is lower, by up to 10% for thermal plants and 3% for others. Capacity: the higher fossil value comes from Global Energy Monitor, which is gross, by up to 10%. |
| `pumped_storage` | The value lies between the other source's hydro without and with its pumped storage. |
| `size_threshold` | The lower fossil capacity comes from Global Energy Monitor, which omits small plants, by up to 20%. |
| `solar_ac_dc` | Solar capacity differs by up to 30%. |

Percentages are relative to the higher value. They are judgements, stored in
[thresholds.toml](../energyalmanac/data/thresholds.toml).

## Other codes

| Code | Meaning |
|---|---|
| `missing_value` | Only one source reports a value. |
| `same_value` | The values are within 0.1%, which suggests a common origin, but none is documented. |
| `shared_upstream` | One source takes the value from the other, or both use the same source. |
| `unexplained` | No known cause fits. |

## Upstream sources

[upstream_ember.csv](../energyalmanac/data/upstream_ember.csv) records where Ember takes its values
from, by country and technology. It was extracted from Ember's methodology of 2026-09-22 with a
script, and countries with unusual wording were read by hand. An empty technology is the default for a
country. China's generation is missing, because the methodology only refers to another document.

EIA's upstream sources are not documented in its data file. EIA therefore only counts as its own
origin, and other common origins stay hidden.

## Results

[The notebook](../notebooks/compare_ember_eia.ipynb) compares both sources for 10 countries. Results for
2024, with Ember's release of 2026-12-01 and EIA's of 2026-12-18:

| | Compared | Differ | With a possible cause | Share |
|---|---:|---:|---:|---:|
| 10 countries, capacity | 65 | 36 | 22 | 61% |
| 10 countries, generation | 85 | 54 | 33 | 61% |
| Other countries, capacity | 1,226 | 181 | 72 | 40% |
| Other countries, generation | 1,615 | 478 | 309 | 65% |

The limits were set with the 10 countries in view, so the other countries are the more honest test.

**Timing matters most for recent generation.** Where Ember takes generation from EIA, under 1% of the
values differed in 2015 to 2018, but 24% do in 2024 and 48% in 2025. Ember's methodology says that it
estimates recent years from monthly data. `different_vintage` marks these cases. Without it, the share
for generation in other countries would be 21%.

**What stays unexplained.** The largest groups in 2024 are fossil capacity (71 cases) and solar generation
(64 cases). Ember's solar value is usually the higher one, and in 37 of the 64 cases its methodology
names EIA as the source. EIA's file does not explain why.
