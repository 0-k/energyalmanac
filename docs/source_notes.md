# Source notes (M0)

Checked on 2026-12-23 against the live files. Counts describe these exact releases and will change with later ones.

| File | Last-Modified | Size | SHA-256 |
|---|---|---|---|
| Ember `release_generation_yearly_global.csv` | 2026-12-01 | 16.1 MB | `130295933e12e7918c64a998b71aef07e7c139d470b1c0f520a937a1767b3f81` |
| Ember `release_generation_yearly_lower.csv` (Europe) | 2026-12-01 | 4.1 MB | `817c052fe52dc5bc9de1374bdbe63e678162d568b94c3630beffa5c4f2a9496c` |
| Ember `ember_electricity_data_methodology.pdf` | 2026-09-22 | 1.5 MB | `67c5eaac3bfbeb7e67bb786f9ea9680f67f6f26e75318560562ee52d439de908` |
| EIA `INTL.zip` (bulk file) | 2026-12-18 | 16.7 MB | `cad34382f994e332b1d9ee49c0a64c014ddf794ed43b9ff78260e7267095595a` |

## Answers to the [unverified] items

| Item in the design doc | Answer |
|---|---|
| Ember column spelling | Recorded below. |
| EIA has capacity | Yes, activity `7`, in million kW (= GW). Fossil capacity is **not** split by fuel. |
| EIA product and activity IDs | Recorded below, from the bulk file. |
| EIA is net generation | Yes, the series are named "net generation". |
| EIA is net capacity | **Not answered.** The series only say "installed capacity". Use basis `unknown`. |
| EIA CO2 scope | Whole economy, by fuel (coal, petroleum, natural gas, total). **Do not load it as `emissions`.** |

Not checked: the live EIA API (no key was available), and whether the Ember API offers more capacity detail than the CSV.

## Ember

### Header

Global file, 24 columns:

```text
Area, ISO 3 code, Year, Area type, Electricity source, Is aggregated source,
Generation (TWh), Generation YoY change (TWh), Generation YoY change (%),
Share of generation (%), Share of generation YoY change (% points), Capacity (GW),
Emissions (MtCO2e), Emissions YoY change (MtCO2e), Emissions YoY change (%),
Share of emissions (%), Emissions intensity (gCO2e/kWh), Continent, Ember region,
EU member, OECD member, G20 member, G7 member, ASEAN member
```

The European file has the same columns **except `Capacity (GW)`, which is missing**. So neither file gives capacity for hard coal, lignite, onshore wind or offshore wind.

### Coverage

| | Global | Europe |
|---|---|---|
| Rows | 104,169 | 27,541 |
| Years | 1985-2025 | 1985-2025 |
| Countries (`Area type` = `Country or economy`) | 209 | 37 |
| Regions (`Area type` = `Region`) | 15 | 1 (EU) |
| Duplicates of area, year and source | 0 | 0 |

- Global countries by first year: 22 from 1985, 30 more from 1990, and nearly all others from 2000.
- Countries by last year: 95 end in 2025, 99 in 2024, 14 in 2023, and Ukraine in 2022.

### Areas

- Every country row has an ISO 3 code, and Kosovo is already `XKX`. **There are no unmapped countries.** The code column can be used directly, with `countries.csv` as a check.
- Regions have no code. Drop them by `Area type`: ASEAN, AU, Africa, Asia, EU, Europe, G20, G7, Latin America and Caribbean, MENA, Middle East, North America, OECD, Oceania, World.

### Labels in `Electricity source`

| Label | File | Proposed code |
|---|---|---|
| `Solar` | both | `solar` |
| `Wind` | both | `wind` |
| `Onshore wind`, `Offshore wind` | Europe | `onwind`, `offwind` |
| `Hydro` | both | `hydro` |
| `Bioenergy` | both | `bioenergy` |
| `Other renewables` | both | `other_renewables` |
| `Nuclear` | both | `nuclear` |
| `Coal` | both | `coal_total` |
| `Hard coal`, `Lignite` | Europe | `hard_coal`, `lignite` |
| `Gas` | both | `gas` |
| `Other fossil` | both | `other_fossil` |
| `Fossil`, `Renewables`, `Total generation` | both | `fossil`, `renewables`, `total` |
| `Clean`, `Wind and solar`, `Hydro, bioenergy and other renewables` | both | exclude (other groupings) |
| `Thermal` | Europe | exclude (other grouping) |
| `Demand`, `Net imports` | both | no technology; the metrics `demand` and `net_imports`, from the global file |

- **`Is aggregated source` cannot be used to select the detailed rows.** In the European file `Hard coal` is flagged `True` but `Lignite` is `False`. In both files `Net imports` is `False`. Select by label.
- All negative generation values are `Net imports`.
- `Offshore wind` rows exist for only 11 countries. For the others the row is absent, not zero.

### The two files agree

All 21,767 country rows that share a year and label have identical generation and emissions. In the European file, hard coal + lignite equals coal and onshore + offshore equals wind, within 0.001 TWh of rounding. Taking only the four finer labels from the European file therefore loses nothing.

### Capacity gaps

Country rows for the nine base technologies. "Null, generating" means that capacity is null although generation is above zero.

| Technology | Rows | Capacity null | Null, generating | Capacity zero, generating |
|---|---:|---:|---:|---:|
| Bioenergy | 5,845 | 686 | 388 | 323 |
| Coal | 5,801 | 3,589 | 700 | 63 |
| Gas | 5,734 | 2,537 | 689 | 87 |
| Hydro | 5,816 | 712 | 601 | 104 |
| Nuclear | 5,453 | 678 | 312 | 3 |
| Other fossil | 5,911 | 1,526 | 1,277 | 184 |
| Other renewables | 4,927 | 411 | 39 | 336 |
| Solar | 5,849 | 666 | 115 | 504 |
| Wind | 5,659 | 664 | 212 | 187 |

Countries with a null capacity, by year:

| Year | Bio | Coal | Gas | Hydro | Nuclear | Other fossil | Other ren. | Solar | Wind |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1985-1989 (each) | 16 | 21 | 22 | 21 | 19 | 21 | 0 | 12 | 14 |
| 1990-1999 (each) | 52 | 52 | 52 | 52 | 50 | 52 | 33 | 52 | 52 |
| 2000 | 3 | 117 | 74 | 4 | 3 | 34 | 3 | 3 | 2 |
| 2005 | 3 | 117 | 75 | 3 | 3 | 35 | 3 | 3 | 2 |
| 2010 | 3 | 117 | 76 | 3 | 3 | 35 | 3 | 3 | 3 |
| 2015 | 3 | 118 | 77 | 3 | 3 | 35 | 3 | 3 | 3 |
| 2020 | 3 | 118 | 77 | 3 | 3 | 35 | 3 | 3 | 3 |
| 2023 | 3 | 118 | 77 | 3 | 3 | 34 | 3 | 3 | 3 |
| 2024 | 4 | 109 | 67 | 4 | 4 | 35 | 3 | 4 | 4 |
| 2025 | 10 | 35 | 18 | 10 | 7 | 33 | 6 | 10 | 10 |

- There is **no capacity before 2000**.
- Most coal and gas nulls are countries without such plants. From 2000 to 2024, 988 null rows do have generation, most often other fossil.
- The 2025 counts look lower only because just 95 countries have reported.
- **Capacity totals can be incomplete without saying so.** 892 of 5,268 reported `Total generation` capacities belong to a country and year in which a generating technology has null capacity.
- **Some zeros are not real zeros.** In 2024, 67 rows have zero capacity but positive generation, such as geothermal-heavy Kenya, Iceland and New Zealand under `Other renewables`. Keep the reported zero, but flag it.
- The ten M3 countries have no null capacity in 2024.

### Capacity factors above 1

Using the average of two year-ends where both exist, 996 of 20,622 rows exceed 1. The largest group is other fossil (402), then bioenergy (277) and gas (160). As an `error`, this check would be too noisy to read. Known contributors are missing small plants, co-firing booked entirely as gas, and gross generation divided by net capacity. The last one pushes nuclear slightly above 1, as in Finland in 2023 (1.09).

### Definitions confirmed in the methodology

- Lifecycle CO2e over 100 years, calculated as generation times emission factors, not measured. Bioenergy, hydro, solar, other renewables and other fossil use one global factor each.
- Annual generation is intended to be gross.
- Coal and gas capacity is mostly from Global Energy Monitor (gross, plants above 50 MW) and the rest mostly from IRENA (net), but **the choice varies by country**. The upstream table must therefore be per country, not only per technology.
- **Ember also uses EIA generation data** for many countries, including the USA.

## EIA International

### No key is needed

EIA publishes the whole dataset as a bulk download: `https://www.eia.gov/opendata/bulk/INTL.zip`, listed in `https://www.eia.gov/opendata/bulk/manifest.txt`. It holds one JSON object per line. Series IDs have this form:

```text
INTL.{product}-{activity}-{area}-{unit}.{frequency}     e.g. INTL.116-7-DEU-MK.A
```

I recommend it over the API: no key, no paging, and one file that can be cached and hashed like Ember's.

### Working IDs

Generation is activity `12`, unit `BKWH` (billion kWh = TWh). Capacity is activity `7`, unit `MK` (million kW = GW).

| Product | Name | Generation | Capacity | Proposed code |
|---:|---|---|---|---|
| 2 | Electricity (total) | yes | yes | `total`, but includes pumped storage |
| 28 | Fossil fuels | yes | yes | `fossil` |
| 30 | Coal | yes | **no** | `coal_total` |
| 31 | Natural gas | yes | **no** | `gas` |
| 32 | Petroleum | yes | **no** | `oil` |
| 2890 | Other gases | yes | **no** | child of `other_fossil` |
| 27 | Nuclear | yes | yes | `nuclear` |
| 29 | Renewables | yes | yes | `renewables` |
| 33 | Hydro | yes | yes | `hydro` |
| 37 | Wind | yes | yes | `wind` |
| 116 | Solar | yes | yes | `solar` |
| 117 | Tide and wave | yes | yes | `marine` |
| 35 | Geothermal | yes | yes | `geothermal` |
| 38 | Biomass and waste | yes | yes | `bioenergy`, but includes waste |
| 82 | Pumped storage | yes | yes | `pumped_storage` |
| 34, 36 | Non-hydro renewables; solar, tide, wave, fuel cell | yes | yes | exclude (other groupings) |

- Fossil generation equals the sum of 30, 31, 32 and 2890 within 1% in all 5,601 country-years checked from 2000.
- The total equals fossil + nuclear + renewables + pumped storage. **Pumped-storage generation is negative**, because it is net of pumping. The "negative value is an error" check needs an exception for it.
- CO2 is activity `8`, products 4002, 4006, 4008 and 4010.

### Coverage and codes

- 1980-2025, with about 215 areas reporting in recent years.
- Area codes are mostly ISO 3. Exceptions to map or exclude: `XKS` (Kosovo, our `XKX`), `WORL`, `NLDA`, `YUG`, `SUN`, `DDR`, `DEUW`, `SCG`, `CSK`, `USIQ`, `HITZ`.
- Missing values are the strings `NA`, `--` and `ie`. No official definition was found in the documentation page checked. Load all three as null.

## First look at Ember against EIA, 2024

This is a preview for the M3 decision, not the M3 comparison. EIA relative to Ember:

| | Total generation | Solar capacity | Hydro capacity | Fossil capacity |
|---|---:|---:|---:|---:|
| DEU | -0.2% | 0.0% | -17.8% | +31.1% |
| FRA | -3.7% | 0.0% | -22.1% | -9.6% |
| POL | -1.3% | -7.0% | -38.2% | +4.6% |
| ESP | -2.9% | 0.0% | -18.3% | +16.1% |
| GBR | -5.7% | 0.0% | -13.7% | +10.1% |
| USA | 0.0% | -0.5% | -5.0% | -7.9% |
| CHN | +0.5% | 0.0% | 0.0% | +8.8% |
| IND | -0.7% | 0.0% | 0.0% | +7.9% |
| BRA | -2.3% | 0.0% | 0.0% | +60.1% |
| ZAF | -6.7% | 0.0% | +0.2% | -5.3% |

- **Fossil and hydro capacity differ a lot.** Pumped and mixed storage plants are a possible cause for hydro in Europe; this has not been checked.
- **Solar capacity is nearly identical in 8 of 10 countries**, which suggests a common upstream source. EIA's upstream has not been confirmed.
- **US solar, wind and nuclear generation match** because Ember takes US generation from EIA. That is not independent confirmation.
- **EIA's South African wind generation looks wrong.** It falls from 9.72 TWh in 2023 to 1.07 TWh in 2024, while Ember reports 11.10 TWh. This is the kind of finding `compare` should surface.

## IRENA

No file from IRENA was downloaded, because its terms prohibit automated access. What is known about the format,
and from where, is in [irena.md](irena.md).

## Changes to the design

Accepted on 2026-12-23 and included in `design.md`. Changes 4 to 6 are for M2 and M3.

1. Use the EIA bulk file instead of the API.
2. Compare coal and gas between Ember and EIA for generation only. For capacity, compare at `fossil` level.
3. Report hard coal, lignite, onshore and offshore wind for generation and emissions only.
4. Lower the capacity-factor check from `error` to `warning`, and add a check for zero or null capacity with positive generation.
5. Allow negative values for `pumped_storage` generation.
6. Store upstream sources per country as well as per metric and technology.
