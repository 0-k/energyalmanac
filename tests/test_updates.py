"""Automatic updates, which are off unless the user asks for them."""

import pytest

import energyalmanac as ea
from energyalmanac import cache, cli, http_api, mcp_server


@pytest.fixture
def downloads(offline, monkeypatch):
    """URLs in the order in which they are downloaded, still without the network."""
    urls, copy = [], cache._download
    monkeypatch.setattr(cache, "_download", lambda url, path: (urls.append(url), copy(url, path))[1])
    return urls


def test_only_old_data_is_downloaded(downloads):
    release = ea.update("ember", max_age_days=30)
    assert len(downloads) == 2
    assert ea.update("ember", max_age_days=30) == release
    assert len(downloads) == 2
    # The files are still the same, but this has to be checked.
    assert ea.update("ember", max_age_days=0) == ea.update("ember") == release
    assert len(downloads) == 6


def test_a_failed_update_does_not_count(downloads, monkeypatch):
    ea.update("ember")
    (cache.cache_dir() / "ember" / "last_update.txt").write_text("2026-01-01T00:00:00+00:00")
    with monkeypatch.context() as patch:
        patch.setattr(cache, "_download", lambda url, path: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            ea.update("ember", max_age_days=30)
    ea.update("ember", max_age_days=30)
    assert len(downloads) == 4


@pytest.mark.parametrize("arguments", [["api"], ["mcp"], ["mcp", "--http"]])
def test_servers_only_update_on_request(arguments, monkeypatch):
    calls = []
    monkeypatch.setattr(cache, "keep_updated", calls.append)
    monkeypatch.setattr(http_api, "run", lambda *_, **__: None)
    monkeypatch.setattr(mcp_server, "run", lambda: None)
    monkeypatch.setattr(mcp_server, "run_http", lambda *_, **__: None)
    cli.main(arguments)
    assert calls == []
    cli.main([*arguments, "--update-days", "30"])
    assert calls == [30]
    with pytest.raises(SystemExit):
        cli.main([*arguments, "--update-days", "0"])


def test_a_server_survives_a_failed_update(downloads, monkeypatch, capsys):
    class Stop(Exception):
        pass

    def stop(seconds):
        raise Stop

    def start(target, **_):
        with pytest.raises(Stop):
            target()
        return type("Thread", (), {"start": lambda self: None})()

    def fail_for_eia(url, path, copy=cache._download):
        if "eia" in url:
            raise OSError("no connection")
        return copy(url, path)

    monkeypatch.setattr(cache, "_download", fail_for_eia)
    monkeypatch.setattr(cache.time, "sleep", stop)
    monkeypatch.setattr(cache.threading, "Thread", start)
    cache.keep_updated(30)
    assert cache.releases("ember") and not cache.releases("eia")
    assert "Could not update eia: no connection" in capsys.readouterr().err
