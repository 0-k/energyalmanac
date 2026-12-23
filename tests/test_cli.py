import pytest

from energyalmanac import cache, cli


def test_update_downloads_all_sources(offline, capsys):
    assert cli.main(["update"]) == 0
    assert capsys.readouterr().out.splitlines() == ["ember: release 2026-12-01", "eia: release 2026-12-01"]


def test_update_one_source(offline):
    cli.main(["update", "eia"])
    assert cache.releases("eia") and not cache.releases("ember")


def test_unknown_source(offline, capsys):
    with pytest.raises(SystemExit):
        cli.main(["update", "irena"])
    assert "Available sources" in capsys.readouterr().err


def test_import_irena(offline, tmp_path, capsys):
    path = tmp_path / "synthetic.csv"
    path.write_text("Country/area,Technology,Year,Electricity capacity statistics\nGermany,Oil,2024,1\n")
    assert cli.main(["import-irena", str(path)]) == 0
    assert capsys.readouterr().out.startswith("irena: release ")


def test_api_is_local_by_default(monkeypatch):
    from energyalmanac import http_api

    monkeypatch.setattr(http_api.uvicorn, "run", lambda app, host, port, **_: started.append((host, port)))
    started = []
    cli.main(["api"])
    assert started == [("127.0.0.1", 8000)]
