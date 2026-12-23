"""Rules that both servers share."""

import pytest

import energyalmanac as ea
from energyalmanac import service


@pytest.fixture
def with_irena(both, tmp_path):
    path = tmp_path / "synthetic.csv"
    path.write_text("Country/area,Technology,Year,Electricity capacity statistics\nGermany,Oil,2024,1\n")
    ea.load_irena(path)


def test_restricted_sources_are_not_served(with_irena):
    assert "irena" not in [source["source"] for source in service.list_options()["sources"]]
    rows = service.get_statistics(country="DEU", metric="capacity", year=2024, source=None)["rows"]
    assert {row["source"] for row in rows} == {"ember", "eia"}
    for request in (
        lambda: service.get_statistics(source="irena"),
        lambda: service.compare_sources(sources=["ember", "irena"]),
        lambda: service.country_profile("DEU", 2024, source="irena"),
    ):
        with pytest.raises(ValueError, match="bar redistribution"):
            request()


def test_a_private_server_can_serve_them(with_irena, monkeypatch):
    monkeypatch.setattr(service, "allow_restricted", True)
    assert service.get_statistics(source="irena")["rows"][0]["source"] == "irena"
