# energyalmanac

National electricity statistics for energy modelers: installed capacity, annual generation and
power-sector emissions by country, technology and year, plus figures calculated from them, such as emissions
per kWh and capacity factors. All values share one tidy schema, and every
row names its source, release and definition.

You can use it from Python, through an [MCP server for AI assistants](#use-with-an-ai-assistant) or through an
[HTTP API](#http-api). Charts carry their unit, source and release:

![Line chart of electricity generation in Germany by technology](https://raw.githubusercontent.com/0-k/energyalmanac/master/docs/example_chart.png)

**Status:** early development. The sources are [Ember](https://ember-energy.org/) and the
[U.S. Energy Information Administration](https://www.eia.gov/international/) (EIA). Files that you export
from [IRENASTAT](https://github.com/0-k/energyalmanac/blob/master/docs/irena.md) can be added. Plans are in the [design document](https://github.com/0-k/energyalmanac/blob/master/docs/design.md).

## Installation

Not on PyPI yet. Requires Python 3.11 or newer.

```bash
pip install git+https://github.com/0-k/energyalmanac
```

## Usage

Download the data once, in Python or with `energyalmanac update` in a terminal. Only `update` uses the network, and older releases stay in the cache. In a script that runs often, `ea.update("ember", max_age_days=30)` only downloads if the last update is older than that.

```python
import energyalmanac as ea

ea.update("ember")
ea.update("eia")

solar = ea.get(country="DEU", metric="capacity", technology="solar", year=2024)
print(solar["value"].item(), solar["unit"].item(), solar["basis"].item())  # 91.2 GW mixed
```

`get` returns one row per value. Each filter takes one value or several, and unknown values raise an
error with suggestions. `unit` converts the values with
[energyunits](https://github.com/0-k/energyunits):

```python
import energyalmanac as ea

wind = ea.get(country=["DEU", "KEN"], metric="generation", technology="wind", year=range(2023, 2025))
print(len(wind))  # 4

solar = ea.get(country="DEU", metric="capacity", technology="solar", year=2024, unit="MW")
print(solar["value"].item(), solar["unit"].item())  # 91200.0 MW

try:
    ea.get(country="Germany")
except ValueError as error:
    print(error)  # Unknown country 'Germany'. Did you mean 'DEU'?
```

Figures such as emissions per kWh, capacity factors, shares and growth rates are requested like a metric. They
have the status `derived`, and their label holds the formula. All are listed in
[docs/figures.md](https://github.com/0-k/energyalmanac/blob/master/docs/figures.md):

```python
import energyalmanac as ea

intensity = ea.get(country="DEU", metric="emission_intensity", technology="total", year=2024)
print(round(intensity["value"].item()), intensity["unit"].item())  # 340 g/kWh
print(intensity["source_label"].item())  # Calculated: emissions / generation

imports = ea.get(country="DEU", metric="import_share", year=2024)
print(round(imports["value"].item(), 1), imports["unit"].item())  # 5.1 %
```

`lcoe` gives the levelised cost of electricity of new power plants and its parts, for 21 countries in 2025. It
needs no download:

```python
import energyalmanac as ea

for row in ea.lcoe("FRA", ["onwind", "gas_ccgt", "nuclear_near_term"]).itertuples():
    print(f"{row.label}: {row.value:.0f} {row.unit}, of which investment {row.investment:.0f}")
```

```text
Nuclear, near term: 141 USD/MWh, of which investment 86
Onshore wind: 73 USD/MWh, of which investment 52
Gas (CCGT): 95 USD/MWh, of which investment 12
```

These are model results with a 5% real discount rate and 50 USD/t CO2, not statistics. Read
[docs/lcoe.md](https://github.com/0-k/energyalmanac/blob/master/docs/lcoe.md) before you use them.

`profile` shows one country and year with one row per technology, and `sources` lists the licence,
attribution, release and file hashes:

```python
import energyalmanac as ea

germany = ea.profile("DEU", 2024).set_index("technology")
print(germany.loc["lignite", "generation_TWh"])  # 78.88
print(germany.loc["lignite", "parent"])  # coal_total

print(ea.sources().set_index("source").loc["ember", "licence"])  # CC-BY-4.0
```

`compare` puts the sources side by side and names possible causes of the differences:

```python
import energyalmanac as ea

result = ea.compare(country="DEU", metric="capacity", year=2024)
for row in result[~result["agrees"]].itertuples():
    print(f"{row.technology}: {row.value_a:.1f} and {row.value_b:.1f} GW, {', '.join(row.reasons)}")
```

```text
fossil: 68.8 and 90.2 GW, unexplained
hydro: 5.5 and 4.5 GW, pumped_storage
bioenergy: 8.9 and 9.9 GW, category_scope
other_renewables: 1.1 and 0.0 GW, unexplained
```

The reason codes and their limits are described in [docs/compare.md](https://github.com/0-k/energyalmanac/blob/master/docs/compare.md).

`check` lists implausible values. It only flags them, and a finding is a reason to look closer, not
proof of an error:

```python
import energyalmanac as ea

for message in ea.check(country="KEN", year=2024)["message"]:
    print("-", message)
```

```text
- Capacity is zero, but generation is 6 TWh
- Capacity factor 0.56 is above the typical 0.5: 2.17 TWh from 0.44 GW
```

The rules and thresholds are described in [docs/checks.md](https://github.com/0-k/energyalmanac/blob/master/docs/checks.md).

## Use with an AI assistant

The package includes an [MCP](https://modelcontextprotocol.io/) server, so an assistant can look up and
compare the statistics with their units, definitions and attribution:

```bash
pip install "energyalmanac[mcp] @ git+https://github.com/0-k/energyalmanac"
energyalmanac update
```

Then add the server to your assistant. Many clients use this format:

```json
{
  "mcpServers": {
    "energyalmanac": {"command": "energyalmanac", "args": ["mcp"]}
  }
}
```

Answers are JSON by default. You can also ask for a CSV file or a chart, such as "make a chart of emissions per
kWh in Germany, France, Poland and Spain since 2016". This is the server's answer to such a request, shown in the
[MCP Inspector](https://github.com/modelcontextprotocol/inspector), a test client without an AI model:

![MCP Inspector with the tools of energyalmanac, a request and the chart that the server returned](https://raw.githubusercontent.com/0-k/energyalmanac/master/docs/mcp_inspector.png)

If the client does not find the command, use its full path. The server is read-only and never downloads
anything, unless you start it with `--update-days 30` to refresh data that is older than 30 days.

## HTTP API

Other programs can get the same answers as JSON:

```bash
pip install "energyalmanac[api] @ git+https://github.com/0-k/energyalmanac"
energyalmanac update
energyalmanac api
curl "http://127.0.0.1:8000/statistics?country=ESP&metric=capacity&technology=solar&year=2024"
```

All paths, and how to run either server remotely, are in [docs/servers.md](https://github.com/0-k/energyalmanac/blob/master/docs/servers.md).

## Reading the numbers

- **Technologies form a tree** ([technologies.csv](https://github.com/0-k/energyalmanac/blob/master/energyalmanac/data/technologies.csv)). Tables
  contain aggregates and their parts, so do not sum over all rows.
- **`basis` holds the definition**, such as `net` or `gross` capacity. `mixed` means that it varies
  by country or fuel.
- **Some values are ours.** Rows with the status `derived` are figures that you requested, or sums that the
  source does not report, such as EIA's total without pumped storage.
- **EIA does not split fossil capacity by fuel**, and it has no power-sector emissions.
- **Ember's emissions are lifecycle CO2e**, not combustion CO2. Do not compare them with national
  inventories.
- **`NaN` is not zero.** `NaN` means that the source reports no value. Ember has no capacity before
  2000, and none for hard coal, lignite, onshore wind or offshore wind.
- **A reported zero can be wrong.** For some countries Ember reports zero capacity although there is
  generation.

More details are in the [source notes](https://github.com/0-k/energyalmanac/blob/master/docs/source_notes.md).

## Cache

Data is stored in the user cache directory of your platform. Set `ENERGYALMANAC_CACHE_DIR` to use
another directory.

## Development

```bash
pip install -e ".[dev]"
pytest              # offline, with small excerpts of real data
pytest -m live      # downloads the current files
black . && isort . && flake8
```

## License

The code is MIT licensed, see [LICENSE](https://github.com/0-k/energyalmanac/blob/master/LICENSE). The font of the charts, IBM Plex Sans, is under the [SIL Open Font License](https://github.com/0-k/energyalmanac/blob/master/energyalmanac/fonts/OFL.txt). The data keeps the licence of its source: Ember's
data is [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) and must be attributed. EIA's data is
in the public domain, and EIA asks for attribution. The LCOE table is adapted from a report of the OECD Nuclear
Energy Agency under CC-BY-4.0, which requires attribution and a disclaimer. IRENA's data is not included and may not be
redistributed without permission.

Please cite both the source of the data and energyalmanac. Every answer of the servers contains both
citations, and [CITATION.cff](https://github.com/0-k/energyalmanac/blob/master/CITATION.cff) describes the software.
