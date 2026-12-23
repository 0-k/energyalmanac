"""Levelised costs of electricity (LCOE) from a report of the OECD Nuclear Energy Agency (NEA).

They are model results that depend on assumptions, not statistics, so they have their own table and are
no metric of ``get`` or ``compare``. The table is part of the package and needs no download. How it was made
is described in ``docs/lcoe.md``.
"""

import warnings

import pandas as pd

from . import schema
from .query import as_list, check_known

SOURCE = "nea"
RELEASE = "2025"
UNIT = "USD/MWh"

#: The licence of the report requires this text wherever its data is used in another form.
DISCLAIMER = (
    "This is an adaptation of an original work by the OECD. The opinions expressed and arguments employed in "
    "this adaptation should not be reported as representing the official views of the OECD or of its Member "
    "countries."
)

#: The same for all countries and technologies.
DISCOUNT_RATE = 0.05
CARBON_PRICE = 50.0  # USD per tonne of CO2

#: The parts of the LCOE, in USD/MWh.
PARTS = ["investment", "decommissioning", "fuel", "om_fixed", "om_variable", "carbon"]

#: What a chart shows if no technology is requested: plants that could be built today.
MAIN_TECHNOLOGIES = [
    "onwind",
    "offwind",
    "solar_pv",
    "hydro_reservoir",
    "biomass",
    "geothermal",
    "nuclear_near_term",
    "coal",
    "gas_ccgt",
]


def technologies() -> pd.DataFrame:
    """Technologies with an LCOE. ``group`` is the matching technology of the statistics, if there is one."""
    return schema.read_data("lcoe_technologies.csv")


def countries() -> list:
    """ISO codes of the countries in the report."""
    return sorted(schema.read_data("lcoe_nea.csv")["country"].unique())


def lcoe(country=None, technology=None) -> pd.DataFrame:
    """Levelised costs of electricity by country and technology, one row per plant design.

    Args:
        country: ISO 3166-1 alpha-3 code(s), e.g. ``"DEU"``. The report covers 21 countries.
        technology: Code(s) such as ``"gas_ccgt"``, or a technology of the statistics such as ``"gas"``,
            which gives all its plants.

    ``None`` means all. Unknown values raise a ``ValueError``. Valid values without data give an empty table
    and a warning.

    ``value`` and its parts (``investment`` to ``carbon``) are in USD/MWh. A part that does not apply is
    ``NaN``. ``overnight_cost`` is in USD/kW, and ``capacity_factor`` is a fraction. The measure ``lcos`` is
    the cost of storage without charging. The report does not state the price year.
    """
    data = schema.read_data("lcoe_nea.csv")
    numbers = ["value", *PARTS, "overnight_cost", "capacity_factor", "net_capacity_mw"]
    data[numbers] = data[numbers].apply(pd.to_numeric)
    info = technologies().set_index("technology")
    if technology is not None:
        data = data[data["technology"].isin(_plants(as_list(technology), info))]
    available = data["country"].unique()
    if country is not None:
        country = as_list(country)
        check_known(country, schema.countries().set_index("country")["name"].to_dict(), "country")
        data = data[data["country"].isin(country)]
    data = data.reset_index(drop=True)

    plants = data["technology"]
    notes = plants.map(info["note"]).str.cat(data.pop("note"), sep=". ").str.strip(". ")
    data.insert(2, "label", plants.map(info["label"]))
    data.insert(4, "measure", plants.map(info["measure"]))
    data.insert(6, "unit", UNIT)
    data = data.assign(
        lifetime=pd.to_numeric(plants.map(info["lifetime"])),
        discount_rate=DISCOUNT_RATE,
        carbon_price=CARBON_PRICE,
        price_year="not stated",
        note=notes,
        source=SOURCE,
        release=RELEASE,
    )
    if data.empty:
        data.attrs["note"] = f"No LCOE for this combination. There is data for: {', '.join(available)}."
        warnings.warn(data.attrs["note"], stacklevel=2)
    data.attrs["attribution"] = [schema.lcoe_source()["attribution"].item(), DISCLAIMER]
    return data


def _plants(names: list, info: pd.DataFrame) -> set:
    """The codes themselves, and the plants of the technologies of the statistics."""
    tree = schema.technologies().set_index("code")
    tree = tree.drop(index="low_carbon")
    check_known(names, tree["label"].to_dict() | info["label"].to_dict(), "technology")
    found = set()
    for name in names:
        if name in info.index:
            found.add(name)
            continue
        group = {name}
        # Parents come before their parts in the tree.
        for code, parent in tree["parent"].items():
            if parent in group:
                group.add(code)
        found |= set(info.index[info["group"].isin(group)])
    return found
