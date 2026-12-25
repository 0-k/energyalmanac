"""Compare sources side by side and name possible causes of the differences."""

from itertools import combinations

import numpy as np
import pandas as pd

from . import query, schema
from .checks import thresholds

COLUMNS = [
    "country",
    "year",
    "metric",
    "technology",
    "source_a",
    "source_b",
    "value_a",
    "value_b",
    "unit",
    "difference",
    "relative_difference",
    "agrees",
    "comparable",
    "reasons",
    "shared_upstream",
    "basis_a",
    "basis_b",
    "release_a",
    "release_b",
]

_FOSSIL = {"fossil", "coal_total", "hard_coal", "lignite", "gas", "other_fossil", "oil", "other"}
_THERMAL = _FOSSIL | {"nuclear", "bioenergy", "geothermal", "total"}
_WITH_HYDRO = {"hydro", "renewables", "total"}

#: Categories whose content depends on where a source counts waste.
_WITH_WASTE = {
    "bioenergy": {"bioenergy", "renewables"},
    "other_fossil": {"other_fossil", "other", "fossil"},
}

#: Global Energy Monitor, which covers coal and gas plants above 50 MW with gross capacity.
_GEM = "GEM"


def compare(country=None, metric=None, year=None, technology=None, sources=("ember", "eia")) -> pd.DataFrame:
    """Values of two or more sources side by side, one row per technology and pair of sources.

    Args:
        country, metric, year, technology: Filters as in :func:`energyalmanac.get`. Without
            ``technology``, the table has the most detailed technologies that both sources report.
        sources: Names of the sources to compare, each with its latest cached release.

    ``difference`` is ``value_b - value_a``, and ``relative_difference`` is relative to ``value_a``.
    ``comparable`` is ``False`` if the definitions are known to differ. ``reasons`` lists codes for
    possible causes, not proven ones. They are explained in ``docs/compare.md``.
    """
    sources = list(sources) if not isinstance(sources, str) else [sources]
    if len(set(sources)) < 2:
        raise ValueError(f"compare needs at least two different sources, got {sources}")
    filters = {"country": country, "metric": metric, "year": year, "technology": technology}
    # A generator could only be used for the first source.
    filters = {
        name: list(value) if hasattr(value, "__iter__") and not isinstance(value, str) else value
        for name, value in filters.items()
    }
    technologies = filters.pop("technology")
    if metric is not None:
        query.check_known(query.as_list(filters["metric"]), {name: name for name in schema.UNITS}, "metric")
    if technologies is not None:
        known = schema.technologies().set_index("code")["label"].to_dict()
        query.check_known(query.as_list(technologies), known, "technology")
    # All technologies are needed to choose the level of comparison, and earlier years to explain differences.
    data = {name: query.lookup(**filters, source=name) for name in sources}
    history = {name: query.lookup(**{**filters, "year": None}, source=name) for name in sources}
    tables = [
        _compare_pair(data[a], data[b], technologies, _Context(history[a], history[b], [a, b]))
        for a, b in combinations(sources, 2)
    ]
    result = pd.concat(tables, ignore_index=True)
    incomplete = [table.attrs["incomplete"] for table in data.values() if "incomplete" in table.attrs]
    if incomplete:
        result.attrs["incomplete"] = " ".join(incomplete)
    return result


def _compare_pair(a: pd.DataFrame, b: pd.DataFrame, technology, context: "_Context") -> pd.DataFrame:
    keys = ["country", "year", "metric", "technology"]
    columns = [*keys, "value", "basis", "source", "release"]
    both = a[[*columns, "unit"]].merge(b[columns], on=keys, how="outer", suffixes=("_a", "_b"))
    both = both[both["value_a"].notna() | both["value_b"].notna()]
    both = both[_selected(both, a, b, technology)]
    # An outer merge leaves gaps where a source has no row at all.
    for side, table, name in zip("ab", (a, b), context.names):
        both[f"source_{side}"] = name
        both[f"release_{side}"] = table["release"].iloc[0] if len(table) else None
    both["unit"] = both["metric"].map(schema.UNITS)

    both["difference"] = both["value_b"] - both["value_a"]
    base = both["value_a"].abs().where(both["value_a"] != 0)
    both["relative_difference"] = (both["difference"] / base).where(both["difference"] != 0, 0.0)
    both.loc[both["difference"].isna(), "relative_difference"] = np.nan
    both["agrees"] = [context.agree(a, b) for a, b in zip(both["value_a"], both["value_b"])]

    details = [context.explain(row) for row in both.to_dict("records")]
    both["comparable"] = [comparable for comparable, _, _ in details]
    both["reasons"] = [reasons for _, reasons, _ in details]
    both["shared_upstream"] = ["; ".join(shared) for _, _, shared in details]
    order = {code: number for number, code in enumerate(schema.technologies()["code"])}
    both = both.assign(order=both["technology"].map(order))
    return both.sort_values(["country", "year", "metric", "order"], ignore_index=True)[COLUMNS]


def _selected(both: pd.DataFrame, a: pd.DataFrame, b: pd.DataFrame, technology) -> pd.Series:
    """The requested technologies, or the most detailed ones that both sources report for a metric."""
    if technology is not None:
        return both["technology"].isin(query.as_list(technology))
    parents = schema.technologies().set_index("code")["parent"]
    selected = pd.Series(False, index=both.index)
    for metric, rows in both.groupby("metric"):
        shared = set(a.loc[a["metric"] == metric, "technology"])
        shared &= set(b.loc[b["metric"] == metric, "technology"])
        detailed = shared - {parents[code] for code in shared}
        selected[rows.index] = rows["technology"].isin(detailed)
    return selected


class _Context:
    """What the rules need to know besides the two values of a row."""

    def __init__(self, a: pd.DataFrame, b: pd.DataFrame, names: list):
        self.limits = thresholds()["compare"]
        self.names = names
        keys = ["country", "year", "metric", "technology"]
        self.values = [table.set_index(keys)["value"].to_dict() for table in (a, b)]
        self.last_year = min((table["year"].max() for table in (a, b) if len(table)), default=0)
        self.waste_in = schema.source_info().set_index("source")["waste_in"].to_dict()
        self.upstream = [_Upstream(name) for name in self.names]

    def agree(self, value_a: float, value_b: float) -> bool:
        """Whether two values agree within the limits. A missing value agrees with nothing."""
        difference = abs(value_b - value_a)
        relative = self.limits["agree_relative"] * abs(value_a)
        return bool(difference <= self.limits["agree_absolute"] or difference <= relative)

    def explain(self, row: dict) -> tuple:
        """Return ``comparable``, the reason codes and the shared upstream sources of one row."""
        upstream = [table.find(row) for table in self.upstream]
        shared = sorted(upstream[0] & upstream[1])
        comparable = not (self._waste_differs(row["technology"]) or self._basis_conflicts(row))
        if np.isnan(row["difference"]):
            return comparable, ["missing_value"], shared

        reasons = [] if row["agrees"] else self._causes(row, upstream) or ["unexplained"]
        if shared:
            reasons.append("shared_upstream")
        elif self._same_value(row):
            reasons.append("same_value")
        return comparable, reasons, shared

    def _causes(self, row: dict, upstream: list) -> list:
        rules = {
            "category_scope": self._category_scope(row),
            "different_vintage": self._different_vintage(row, upstream),
            "emissions_scope": row["metric"] == "emissions" and self._basis_conflicts(row),
            "gross_net": self._gross_net(row, upstream),
            "pumped_storage": self._pumped_storage(row),
            "size_threshold": self._size_threshold(row, upstream),
            "solar_ac_dc": self._solar_ac_dc(row),
        }
        return [code for code, applies in rules.items() if applies]

    def _value(self, side: int, row: dict, technology: str, default: float = 0.0) -> float:
        value = self.values[side].get((row["country"], row["year"], row["metric"], technology), np.nan)
        return default if np.isnan(value) else value

    @staticmethod
    def _shortfall(row: dict) -> tuple:
        """The side with the lower value, and by which share it is below the higher one."""
        low, high = sorted((row["value_a"], row["value_b"]))
        return (0 if row["value_a"] == low else 1), (high - low) / high if high > 0 else np.inf

    def _same_value(self, row: dict) -> bool:
        a = abs(row["value_a"])
        large = a > self.limits["agree_absolute"]
        return large and abs(row["difference"]) <= self.limits["same_value_relative"] * a

    @staticmethod
    def _basis_conflicts(row: dict) -> bool:
        known = {row["basis_a"], row["basis_b"]} - {"mixed", "unknown", np.nan, None}
        return len(known) == 2

    def _waste_differs(self, technology: str) -> bool:
        categories = [self.waste_in[name] for name in self.names]
        if "" in categories:  # not documented
            return False
        return categories[0] != categories[1] and any(technology in _WITH_WASTE[name] for name in categories)

    def _category_scope(self, row: dict) -> bool:
        """The source that counts waste here is higher, by a plausible amount.

        The difference must fit into the category where the other source counts waste. If both
        sources report that category, it must differ in the opposite direction.
        """
        if not self._waste_differs(row["technology"]):
            return False
        low, shortfall = self._shortfall(row)
        high = 1 - low
        here, elsewhere = (self.waste_in[self.names[side]] for side in (high, low))
        if row["technology"] not in _WITH_WASTE[here] or shortfall > self.limits["category_scope"]:
            return False
        if abs(row["difference"]) > self._value(low, row, elsewhere):
            return False
        opposite = [self._value(side, row, elsewhere, default=np.nan) for side in (low, high)]
        return np.isnan(opposite).any() or opposite[0] > opposite[1]

    def _different_vintage(self, row: dict, upstream: list) -> bool:
        """One source takes this value from the other, and only the most recent years differ.

        A different definition would show in all years, so one of the recent values is probably older or
        estimated.
        """
        if not {name.upper() for name in self.names} & upstream[0] & upstream[1]:
            return False
        recent = self.last_year - self.limits["vintage_years"]
        earlier = range(recent - self.limits["vintage_agreement_years"] + 1, recent + 1)
        return row["year"] > recent and all(self._agreed_in(row, year) for year in earlier)

    def _agreed_in(self, row: dict, year: int) -> bool:
        values = [self._value(side, {**row, "year": year}, row["technology"], np.nan) for side in (0, 1)]
        return self.agree(*values)

    def _gross_net(self, row: dict, upstream: list) -> bool:
        low, shortfall = self._shortfall(row)
        high = 1 - low
        thermal = row["technology"] in _THERMAL
        if shortfall > self.limits["gross_net_thermal" if thermal else "gross_net_other"]:
            return False
        bases = [row["basis_a"], row["basis_b"]]
        if row["metric"] == "generation":
            return bases[high] in {"gross", "mixed"} and bases[low] == "net"
        if row["metric"] == "capacity":
            return row["technology"] in _FOSSIL and _GEM in upstream[high] and _GEM not in upstream[low]
        return False

    def _pumped_storage(self, row: dict) -> bool:
        """One value lies between hydro without and with the pumped storage of the other source."""
        if row["technology"] not in _WITH_HYDRO:
            return False
        for separate, sign in ((0, 1), (1, -1)):
            storage = self._value(separate, row, "pumped_storage")
            excess = sign * row["difference"]  # of the other source over the one with separate storage
            tolerance = self.limits["agree_absolute"]
            if storage * excess > 0 and abs(excess) <= abs(storage) + tolerance:
                return True
        return False

    def _size_threshold(self, row: dict, upstream: list) -> bool:
        low, shortfall = self._shortfall(row)
        return (
            row["metric"] == "capacity"
            and row["technology"] in _FOSSIL
            and _GEM in upstream[low]
            and _GEM not in upstream[1 - low]
            and shortfall <= self.limits["size_threshold"]
        )

    def _solar_ac_dc(self, row: dict) -> bool:
        _, shortfall = self._shortfall(row)
        solar = row["technology"] in {"solar", "solar_pv"}
        return row["metric"] == "capacity" and solar and shortfall <= self.limits["solar_ac_dc"]


class _Upstream:
    """Known upstream sources. A source without a documented upstream only counts as its own origin."""

    def __init__(self, source: str):
        self.own = {source.upper()}
        self.rows = {}
        if source == "ember":
            for row in schema.upstream(source).to_dict("records"):
                first, last = int(row["first_year"] or 0), int(row["last_year"] or 9999)
                names = set(row["upstream"].split("; "))
                key = row["country"], row["metric"], row["technology"]
                self.rows.setdefault(key, []).append((first, last, names))
        parents = schema.technologies()
        self.parts = parents[parents["parent"] != ""].groupby("parent")["code"].agg(list).to_dict()

    def find(self, row: dict) -> set:
        return self.own | self._find(row["country"], row["metric"], row["technology"], row["year"])

    def _find(self, country: str, metric: str, technology: str, year: int) -> set:
        # First the technology itself, then its parts (coal and gas for fossil), then the default.
        specific = self._valid((country, metric, technology), year)
        if specific:
            return specific
        found = self._valid((country, metric, ""), year)
        for part in self.parts.get(technology, []):
            found = found | self._find(country, metric, part, year)
        return found

    def _valid(self, key: tuple, year: int) -> set:
        return set().union(*(names for first, last, names in self.rows.get(key, []) if first <= year <= last))
