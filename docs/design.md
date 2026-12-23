# energyalmanac: design doc

Status: draft for implementation, 2026-12-23. Owner: Martin Klein.

## 0. Instructions for Claude Code

- Read the whole document, then do **M0 only** (section 10) and report back before writing package code.
- Facts tagged **[verified]** were checked on 2026-12-23. Those tagged **[unverified]** must be checked against the live source first. If reality differs, reality wins: update this document in the same commit.
- Never invent column names, facet IDs, URLs or data values. Tests may use small synthetic fixtures if they are labelled synthetic.
- Do not publish to PyPI, create releases or upload data. Martin does that.
- Prefer readable, boring code. No abstraction until a second source needs it.

## 1. What this is

A free, open-source Python package that gives energy modelers high-level national electricity statistics from several public sources, in one tidy schema, with the definitions and provenance attached. An MCP server exposes the same functions to AI assistants, and an HTTP API to other programs.

Metrics: installed capacity, annual generation, power-sector emissions; by country, technology and year.

**Why it should exist.** Ember, IRENA and EIA can each be queried already, and third-party MCP wrappers exist. What we did not find is an open tool that aligns their definitions and says *why* two numbers differ. Quick lookups by AI assistants, for example for a report or a chart, are the core use (Martin, 2026-12-23). The comparison is the sanity check that sets it apart.

**Users**
1. AI assistants that look up figures through MCP for the people below.
2. Analysts who need a citable country figure or a chart for a report.
3. Energy modelers calibrating or validating a base year (e.g. PyPSA-Earth), in Python or through the HTTP API.

### Non-goals

- Cost and performance assumptions for models. `technologydata` (Open Energy Transition) covers those. The exception is a table of high-level LCOE (section 3.5, decided by Martin on 2026-12-23).
- Plant-level data. `powerplantmatching` covers that.
- Sub-annual data, prices, forecasts and scenarios.
- A web app. A hosted MCP server and API are planned as M6, after the local versions.
- One blended "best" value across sources. We show the sources side by side.
- IEA data that is not openly licensed.

## 2. Principles

1. **No number without its source.** Every row names its source, release and definitions.
2. **Never hide a definition mismatch.** Label it; do not silently correct it.
3. **Never split an aggregate.** If a source reports "Coal", do not guess hard coal and lignite.
4. **Missing is not zero.** Keep nulls distinct from reported zeros.
5. **Derived is labelled.** Our calculations never look like source data.
6. **Same core everywhere.** The MCP tools and the HTTP API are thin wrappers around the Python functions.

## 3. Sources

| | Ember | EIA International | IRENA (IRENASTAT) |
|---|---|---|---|
| Milestone | M1 | M3 | M5 |
| Access | Public CSV download | Public bulk file, no key [verified] | Manual download by the user |
| Licence | CC-BY-4.0 [verified] | Public domain, attribution requested [verified] | Non-commercial with attribution [verified] |
| May we redistribute? | Yes, with attribution | Yes | **No, not without written permission** |
| Capacity | Yes, GW | Yes, million kW (= GW), fossil not split by fuel [verified] | Yes, MW |
| Generation | Yes, TWh | Yes, billion kWh | Yes, GWh |
| Emissions | Yes, power sector, **lifecycle** | No, CO2 is whole-economy [verified] | No |

### 3.1 Ember

- Global yearly CSV [verified]:
  `https://files.ember-energy.org/public-downloads/generation/outputs/release_generation_yearly_global.csv`
- Europe-only yearly CSV, with finer technologies: same path, `release_generation_yearly_lower.csv`
- Methodology: `https://files.ember-energy.org/public-downloads/ember_electricity_data_methodology.pdf`
- The format changed in July 2026: metrics are now **columns, not rows**. Older code and blog posts show the old layout.
- Described columns: area, year, "Electricity source", "Is aggregated source", Generation (TWh), Emissions (MtCO2e), Emissions intensity (gCO2e/kWh), Capacity (GW), shares, year-on-year changes, "EU member", "OECD member". Exact spelling is in `source_notes.md` [verified]. There is also an ISO 3 code column. **The European file has no capacity column.**
- "Electricity source" also contains demand and net imports. They are separate metrics with the technology `total`, never technologies (added 2026-12-23 for the import share).
- Updated twice a month, so record the retrieval date and a file hash.
- The file host's robots.txt disallows crawlers. Fetch only the documented files, only on user request or at the interval that the user chose, and cache them.
- Ember also has an API with a free key. One third-party listing shows installed capacity there at monthly resolution only. Use the CSV.

Definitions that matter [verified from the methodology]:

- **Emissions are intended as full lifecycle values**, including upstream methane, as 100-year CO2e. They are not combustion CO2 and not comparable with national inventories.
- **Annual generation is meant to be gross.** Some countries differ.
- **Capacity:** coal and gas come mainly from Global Energy Monitor (gross, plants above 50 MW). Other fuels come mainly from IRENA (net).
- **Pumped hydro** is excluded from hydro where possible.
- **Solar:** AC and DC reporting is mixed across countries.
- **Global categories:** Bioenergy, Coal, Gas, Hydro, Nuclear, Other Fossil, Other Renewables, Solar, Wind. "Other Fossil" includes oil, manufactured gases and waste. "Other Renewables" is geothermal, tidal and wave.
- **The European file** splits coal into hard coal and lignite, and wind into onshore and offshore.

**Combining the two files (decided 2026-12-23).** Both files can report the same country, year and technology, which would break the unique key in section 4. The global file is the base. From the European file, load only hard coal, lignite, onshore wind and offshore wind. These have generation and emissions but no capacity.

### 3.2 EIA International

Checked in M0 [verified]; IDs and details are in `source_notes.md`.

- Use the bulk file `https://www.eia.gov/opendata/bulk/INTL.zip`. It needs no key. The API (`https://api.eia.gov/v2/international`, key required) was not tested.
- Generation is activity `12` (net, billion kWh). Capacity is activity `7` (million kW); net or gross is not stated, so its basis is `unknown`.
- Coal, gas and petroleum are split for generation only, not for capacity.
- Compare coal and gas with Ember for generation only. Compare capacity at `fossil` level.
- The total includes pumped storage, whose generation is negative because it is net of pumping.
- CO2 is whole-economy. Do not load it as `emissions`.

### 3.3 IRENA

- Database: `https://pxweb.irena.org/pxweb/en/IRENASTAT/`
- The site terms prohibit automated access and limit free use to non-commercial purposes. IRENASTAT-specific terms, if any, prevail; none were found.
- Therefore: **no downloader and no bundled IRENA data.** The user downloads the CSV and we parse it: `ea.load_irena("path/to/file.csv")`.
- IRENA's 2026 publication says pumped hydro is included in total capacity but excluded from total generation.
- `powerplantmatching.data.IRENASTAT` (PyPSA, on GitHub) already handles odd country names and technology labels. Read it first and check its licence before reusing code.
- The loader is based on published code that reads such files and was only tested with synthetic ones. See `irena.md`.
- Martin may ask info@irena.org for permission to redistribute.

### 3.4 Sources are not independent

Ember takes most non-fossil capacity from IRENA. Agreement between those two is not confirmation. Store known upstream sources per source, country, metric and technology, and show them in every comparison.

### 3.5 LCOE: OECD NEA (added 2026-12-23)

- Source: NEA (2026), *The Costs of Generating Electricity 2025*, CC-BY-4.0 except third-party material. Adaptations must carry a disclaimer, which is part of every citation.
- One snapshot for 2025 with 21 countries and 23 technologies, all with a 5% real discount rate and 50 USD/t CO2. The report gives no price year, so values are not converted.
- LCOE is a model result, not a statistic. It has its own table and function, and is not a metric of `get` or `compare`.
- Details, checks and limits are in `lcoe.md`.
- Not used: IRENA's cost report (renewables only, terms do not mention adaptation), EIA (US only, with tax credits), UK government (no nuclear or coal), World Bank (from 2020).

## 4. Data model

One long table, one value per row, stored as Parquet.

| Column | Type | Notes |
|---|---|---|
| `country` | str | ISO 3166-1 alpha-3. Kosovo: `XKX` |
| `year` | int | |
| `metric` | str | `capacity`, `generation`, `emissions`, `demand`, `net_imports`, or a calculated figure |
| `technology` | str | Code from section 5 |
| `value` | float | Nullable |
| `unit` | str | `GW`, `TWh`, `Mt`, or the unit of the figure, fixed per metric |
| `source` | str | `ember`, `eia`, `irena` |
| `release` | str | Source release or retrieval date |
| `source_label` | str | Original technology label, unchanged |
| `basis` | str | See below |
| `status` | str | `reported`, `estimated`, `preliminary`, `derived`, `unknown` |

Unique key: `country, year, metric, technology, source, release, basis`.

`basis` holds the definition relevant to the metric. `unknown` is always allowed and better than a guess.

- capacity: `ac`, `dc`, `mixed`, `net`, `gross`, `unknown`
- generation: `gross`, `net`, `mixed`, `unknown`
- emissions: `combustion_co2`, `lifecycle_co2e`, `unknown`
- demand: as generation. Net imports: `unknown`

For Ember: non-fossil capacity is `net`, except solar, which is `mixed` (AC and DC). Fossil capacity and capacity aggregates are `mixed` (gross from Global Energy Monitor, net from IRENA). Generation is `mixed`: Ember aims for gross, but its US figures match EIA's net generation.

Dataset-level facts go in a second table, `sources`: name, licence, attribution text, URL, retrieval time, file hash, methodology link, upstream sources.

If a source reports all parts of an aggregate but not the aggregate itself, we add the sum with status `derived`. EIA's own total is not loaded, because it includes pumped storage.

World and regional aggregates are dropped in v0.x. Map country names with an explicit table and raise an error on an unmapped name. Never drop it silently.

## 5. Technology mapping

This is the hardest and most valuable part. It lives in a reviewed data file, not in code.

```text
total
├── fossil
│   ├── coal_total        (hard_coal, lignite)
│   ├── gas
│   └── other_fossil      (oil, other)
├── nuclear
└── renewables
    ├── hydro             (excludes pumped storage)
    ├── wind              (onwind, offwind)
    ├── solar             (solar_pv, solar_csp)
    ├── bioenergy
    └── other_renewables  (geothermal, marine)
pumped_storage            (separate, never inside renewables)
```

`technologies.csv`: `code, parent, label, pypsa_carrier, note`
`mapping_<source>.csv`: `source_label, code, note`, plus `file` for Ember, which has two files. An empty code means the label is deliberately excluded.

Rules:

- **Comparison level.** Compare at the most detailed level both sources share. Aggregate the finer one upwards.
- **Roll up only complete sets.** If a child is missing, use the reported parent or return null with a reason.
- **Never sum parents and children together.** Enforce it in code and test it.
- **Waste** is ambiguous between fossil and renewable. Follow each source and note it.

PyPSA names are a convenience column, because the match is not one-to-one:

| Code | PyPSA carrier | Caveat |
|---|---|---|
| `onwind` | `onwind` | |
| `offwind` | `offwind-ac`, `offwind-dc` | Statistics do not split these |
| `solar_pv` | `solar` | |
| `gas` | `OCGT`, `CCGT` | Statistics do not split these |
| `hard_coal` | `coal` | PyPSA `coal` excludes lignite; Ember's "Coal" includes it |
| `lignite` | `lignite` | |
| `pumped_storage` | `PHS` | |

Check carrier names against the current PyPSA-Earth config when filling the file.

## 6. Python API

```python
import energyalmanac as ea

ea.update("ember")                      # download and cache; the only network call

ea.get(country="DEU", metric="capacity", technology="solar",
       year=range(2015, 2026), source="ember")      # -> DataFrame

ea.compare(country="DEU", metric="generation", year=2024)   # -> DataFrame
ea.profile("DEU", 2024, source="ember")                     # -> DataFrame
ea.check(country="DEU", year=2024)                          # -> DataFrame of findings
ea.get(country="DEU", metric="capacity_factor", year=2024)   # calculated figure -> DataFrame
ea.lcoe("DEU", "gas")                                       # LCOE and its parts -> DataFrame
ea.sources()                                                # -> licence, release, citation
ea.load_irena("capacity.csv", "generation.csv")             # files that the user downloaded
```

- Functions return plain DataFrames. Attribution also goes in `df.attrs`, but nothing may depend on it, because pandas can drop `attrs`.
- `get` accepts a scalar or an iterable for each filter. Unknown values raise an error with suggestions. Valid values without data return an empty DataFrame and a warning.
- **Calculated figures** (agreed 2026-12-23) are metrics that `get` only returns on request. They use one source, have the status `derived` and the formula as label. Formulas, limits and checks are in `figures.md`. Nothing is offered that needs further data or assumed efficiencies.
- `get(..., unit="MW")` converts the values with energyunits. The result still has plain floats and a `unit` column.
- `update` is explicit. No function downloads by itself. `update(..., max_age_days=30)` skips a recent source, and a server only updates with `--update-days`. If the cache is empty, say which command to run.
- Cache in the platform user cache directory. Keep older releases so results can be reproduced.

`compare` returns one row per technology and source pair, with both values, absolute and relative difference, both bases, a `comparable` flag, shared upstream sources, and `reasons`.

`reasons` is a list of fixed codes, such as `solar_ac_dc`, `gross_net`, `emissions_scope`, `pumped_storage`, `size_threshold`, `category_scope`, `shared_upstream`, `unexplained`. Assign a code only when metadata supports it, and word it as a possible cause. `unexplained` is a valid and useful result. A cause must fit the direction and size of the difference. The rules and first results are in `compare.md`.

## 7. Plausibility checks

Checks flag; they never change or remove data. Thresholds live in one config file, `thresholds.toml`, tuned on Ember in M2. Results and reasons are in `checks.md`. A check only looks at the most detailed technologies with capacity, so that aggregates do not repeat a finding.

| Check | Rule | Severity |
|---|---|---|
| Negative value | value < 0, except `pumped_storage` generation, which is net of pumping | error |
| Capacity factor | generation / (capacity × 8760 h) > 1, for at least 0.1 GW | warning |
| Missing capacity | capacity is zero or null while generation is above 0.1 TWh and 1% of the total | warning |
| Capacity factor, by technology | outside a typical range, e.g. solar above 0.35 | warning |
| Sum of parts | a complete set of children differs from the reported parent by more than 1% and 0.01 units | warning |
| Year-on-year jump | capacity falls by more than 20% and 0.1 GW | info |
| Combustion efficiency | see below | warning |

**Capacity factor caveat.** Capacity is usually a year-end value. Use the average of the two year-ends when both exist, or fast-growing solar looks wrong.

**Efficiency check: only for `combustion_co2`, and deferred (decided 2026-12-23).** No source is confirmed to provide combustion CO2 yet, so this check is not part of M2. Add it when a source does. Implied efficiency is the fuel emission factor divided by emissions per MWh of electricity. For coal at 0.34 t/MWh fuel and 0.90 t/MWh electricity, that is 38%.

Do **not** run it on Ember's lifecycle emissions, because upstream emissions would make plants look less efficient than they are. Only a one-sided check is valid there. CHP allocation can also distort the result.

## 8. Using energyunits

[`energyunits`](https://github.com/0-k/energyunits) (MIT, same author) handles unit conversion, fuel emission factors and dimension checks. energyalmanac handles sources, definitions, mapping and provenance.

Tested against 0.3.0, commit `9503137`:

```python
import numpy as np
from energyunits import Quantity

Quantity(np.array([1000.0, np.nan, 0.0]), "GWh").to("TWh").value    # [1.0, nan, 0.0]

generation = Quantity(np.array([100.0]), "TWh/a")
capacity = Quantity(np.array([20.0]), "GW")
(generation / capacity).value                                       # [0.571]

Quantity(1, "MWh", "coal").to("t", substance="CO2").value           # 0.34056, per MWh of FUEL
```

- Convert whole columns once at load time. Do not create a `Quantity` per row.
- **Never pass a technology as `substance` for electricity.** `Quantity(100, "TWh", "coal")` means 100 TWh of *fuel*. Used for generation, it understates CO2 by more than half.
- Keep `Quantity` out of the public API: plain floats plus a `unit` column.
- `Mt` carries no CO2 or CO2e meaning. The `basis` column does.

**Dependency blocker.** energyunits is not on PyPI yet (404 on 2026-12-23), although its README says `pip install energyunits`. For development, pin the Git commit. PyPI rejects direct Git dependencies, so energyunits must be published first.

## 9. MCP server and HTTP API

- MCP: `energyalmanac mcp` over stdio, or `--http` for the streamable HTTP transport. Extra: `energyalmanac[mcp]`.
- HTTP API: `energyalmanac api`, built with FastAPI. Extra: `energyalmanac[api]`.
- Both call `service.py`, so their answers are identical. Details are in `servers.md`.
- Both can run locally or remotely. The default address is `127.0.0.1`.
- **Nothing served over HTTP includes IRENA data**, because its terms bar redistribution. Only the MCP server over stdio offers it, to its own user.
- Use the official `mcp` SDK. In 2.4.1 the class is `MCPServer`, from `mcp.server`; older tutorials use `FastMCP`. It requires Python 3.11 or newer.

| Tool | HTTP path | Wraps |
|---|---|---|
| `list_options` | `/options` | Valid countries, technologies, years and sources |
| `get_statistics` | `/statistics` | `get` |
| `compare_sources` | `/compare` | `compare` |
| `country_profile` | `/profile` | `profile` |
| `get_lcoe` | `/lcoe` | `lcoe` |

- Every response includes units, basis, release and attribution, and cites energyalmanac as well as the source.
- JSON is the default. CSV and a simple PNG chart for slides and reports are options, with the same citations.
- Limit rows (default 200) and say when a result was cut.
- Errors suggest valid values, so an assistant can correct itself.
- Tools are read-only and never trigger downloads.

## 10. Milestones

Stop after each milestone and report. (On 2026-12-23, Martin asked to continue through M5 without stopping.)

**M0: Check the facts (no package code)**
- Download both Ember files. Record headers, size, year range, distinct source labels and unmapped area names.
- Probe the EIA API for capacity and generation by technology. Record the working IDs. Skip this if no key is set.
- Count Ember capacity gaps by technology and year.
- Done when: `docs/source_notes.md` answers every [unverified] item, or says why it could not.

**M1: Ember end to end**
- Schema, mapping files, Ember loader, cache, `update`, `get`, `profile`, `sources`.
- Done when: Germany's 2024 profile matches the raw Ember CSV exactly, and every area name and source label is mapped or explicitly excluded.

**M2: Checks**
- `check`, with thresholds tuned on the full Ember dataset. The efficiency check is deferred (section 7).
- Done when: each check has a passing and a failing test, and the number of findings over all countries is small enough to read.

**M3: EIA and compare**
- Done when: a notebook compares Ember and EIA for 10 countries in the latest common year: DEU, FRA, POL, ESP, GBR, USA, CHN, IND, BRA, ZAF.
- **Decision gate.** Are there meaningful differences, and can we explain a useful share of them? If not, stop: Ember's CSV alone is enough, and that is a fine result.
- Result: differences are real, and about 60% have a possible cause. Martin decided to continue.

**M4: MCP server and HTTP API**
- Done when: an assistant answers "How much solar did Spain have in 2024, and do sources agree?" with units, basis and citation.

**M5: IRENA file import and first release**
- `load_irena`, docs, citation file. Martin publishes energyunits first, then energyalmanac.
- Optional: versioned Parquet snapshot on Zenodo with Ember and EIA data only.

**M6: Distribution and hosted version (planned; each step needs Martin's go-ahead)**
1. PyPI release, so that `uvx --from "energyalmanac[mcp]" energyalmanac mcp` starts the server without an installation.
2. Listing in the official MCP registry, which was in preview when checked. It needs the PyPI package, a `server.json`, and an `mcp-name:` line in the README.
3. Docker image with the MCP server, the API, and Ember and EIA data.
4. Hosted MCP server and API at a public HTTPS address, so that people can connect with a link. No IRENA data. Set request limits before opening it.
5. Listing in other directories, such as Smithery or Glama, and in Claude's connector directory. The latter only takes remote servers or plugins. It asks for a privacy policy, a support contact and tool titles with read-only hints. Our tools have both.
- Done when: someone without Python can add the link to their assistant and get a cited figure.

## 11. Repository

```text
energyalmanac/
├── energyalmanac/
│   ├── __init__.py        # public API
│   ├── query.py           # get, profile
│   ├── comparison.py      # compare
│   ├── checks.py
│   ├── schema.py          # columns, allowed values, validation
│   ├── cache.py
│   ├── cli.py
│   ├── service.py         # answers of both servers
│   ├── figures.py
│   ├── costs.py           # lcoe
│   ├── chart.py
│   ├── mcp_server.py
│   ├── http_api.py
│   ├── sources/           # ember.py, eia.py, irena.py
│   └── data/              # technologies.csv, mapping_*.csv, upstream_*.csv, lcoe_*.csv, countries.csv, thresholds
├── docs/
├── notebooks/
├── tests/fixtures/
└── pyproject.toml
```

- Python 3.11+. Core dependencies: pandas, pyarrow, energyunits, requests, and platformdirs for the cache directory.
- Follow energyunits conventions: setuptools, black and isort at line length 110, flake8, pytest, GitHub Actions, README examples run as tests.
- Code is MIT. Each source's data keeps its own licence; state this in the README and in `sources()`.

**Tests**
- Offline by default. Live-source tests are marked and run weekly, not on every push.
- Use small real excerpts as fixtures for Ember and EIA, with attribution. For IRENA, synthetic only.
- Must cover: schema validation, unique key, unmapped label raises an error, no parent-child double counting, null versus zero, unit round trips.
- A changed source header must fail loudly with a clear message.

## 12. Open decisions for Martin

1. **Name conflict.** [almanac-data/energy-almanac](https://github.com/almanac-data/energy-almanac) is an active "open, versioned index of public energy data". It catalogues links and hosts no data, so it is complementary, but the names are nearly identical. California's Energy Commission also has an "Energy Almanac". `energyalmanac` is free on PyPI. Decide before the first public release: keep it, contact them, or rename.
2. **Where the repository lives:** personal account or a neutral organisation.
3. **IRENA permission:** ask, or stay with manual import.
4. **Derived combustion CO2:** offer an estimate from generation, assumed efficiency and IPCC factors? If so, clearly labelled and not before v0.2.
5. **Next emissions source** after v0.1, since only Ember is confirmed to give power-sector emissions so far.
6. **Hosting: where?** Recommendation: a container platform that scales to zero, such as Google Cloud Run in an EU region. The container and the guide are ready (`hosting.md`). Start with a small limit on instances and only make the address public once it has run for a while.
7. **Hosting: cost?** Early use should stay within Cloud Run's free tier. One instance that is busy all the time costs about $65 per month, plus data transfer, which has no limit. Recommendation: at most one instance and a budget alert. The calculation is in `hosting.md`.
8. **Hosting: who operates it?** Someone has to update data, watch errors and pay. Recommendation: Martin, with a personal account and no uptime promise, until there are regular users.
9. **Automatic updates.** Decided 2026-12-23: optional and off by default (`--update-days`). Still open for a hosted server: Ember's robots.txt disallows crawlers, so ask Ember before updating on a schedule.

## 13. Main risks

| Risk | Response |
|---|---|
| Source formats change, as Ember's did in July 2026 | Header checks, cached releases, weekly live test |
| Mapping errors look like real differences | Mapping in reviewed CSV files, original label kept on every row |
| Sources share upstream data, so agreement misleads | Show shared upstream sources in `compare` |
| Maintenance outlives interest | Few sources, decision gate after M3, hosting only as a separate step (M6) |
| A hosted server is misused or becomes expensive | Read-only, row limit, instance and request limits, budget alert |
