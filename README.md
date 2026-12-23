# energyalmanac

National electricity statistics for energy modelers: installed capacity, annual generation and
power-sector emissions by country, technology and year. All values share one tidy schema, and every
row names its source, release and definition.

**Status:** early development, with two sources: [Ember](https://ember-energy.org/) and the
[U.S. Energy Information Administration](https://www.eia.gov/international/) (EIA). Plans are in the
[design document](docs/design.md).

## Installation

Not on PyPI yet. Requires Python 3.11 or newer.

```bash
pip install git+https://github.com/0-k/energyalmanac
```

## Usage

Download the data once. Only `update` uses the network, and older releases stay in the cache.

```python
import energyalmanac as ea

ea.update("ember")
ea.update("eia")

solar = ea.get(country="DEU", metric="capacity", technology="solar", year=2024)
print(solar["value"].item(), solar["unit"].item(), solar["basis"].item())  # 91.2 GW mixed
```

`get` returns one row per value. Each filter takes one value or several, and unknown values raise an
error with suggestions:

```python
import energyalmanac as ea

wind = ea.get(country=["DEU", "KEN"], metric="generation", technology="wind", year=range(2023, 2025))
print(len(wind))  # 4

try:
    ea.get(country="Germany")
except ValueError as error:
    print(error)  # Unknown country 'Germany'. Did you mean 'DEU'?
```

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

The reason codes and their limits are described in [docs/compare.md](docs/compare.md).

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

The rules and thresholds are described in [docs/checks.md](docs/checks.md).

## Reading the numbers

- **Technologies form a tree** ([technologies.csv](energyalmanac/data/technologies.csv)). Tables
  contain aggregates and their parts, so do not sum over all rows.
- **`basis` holds the definition**, such as `net` or `gross` capacity. `mixed` means that it varies
  by country or fuel.
- **Some sums are ours.** Rows with the status `derived` are sums that the source does not report,
  such as EIA's total without pumped storage.
- **EIA does not split fossil capacity by fuel**, and it has no power-sector emissions.
- **Ember's emissions are lifecycle CO2e**, not combustion CO2. Do not compare them with national
  inventories.
- **`NaN` is not zero.** `NaN` means that the source reports no value. Ember has no capacity before
  2000, and none for hard coal, lignite, onshore wind or offshore wind.
- **A reported zero can be wrong.** For some countries Ember reports zero capacity although there is
  generation.

More details are in the [source notes](docs/source_notes.md).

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

The code is MIT licensed, see [LICENSE](LICENSE). The data keeps the licence of its source: Ember's
data is [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) and must be attributed. EIA's data is
in the public domain, and EIA asks for attribution.
