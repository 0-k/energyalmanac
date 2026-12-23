"""The tools are called through an MCP client, as an assistant would do it."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time

import pytest
from mcp import Client, StdioServerParameters

import energyalmanac as ea
from energyalmanac import cache, mcp_server


def call(tool, server=mcp_server.server, **arguments):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(run())


def rows(tool, **arguments):
    result = call(tool, **arguments)
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


def error(tool, **arguments):
    result = call(tool, **arguments)
    assert result.is_error
    return result.content[0].text


def test_tools_are_read_only():
    async def run():
        async with Client(mcp_server.server) as client:
            return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in asyncio.run(run())}
    assert set(tools) == {"list_options", "get_statistics", "compare_sources", "country_profile", "get_lcoe"}
    assert all(tool.annotations.read_only_hint and tool.title and tool.description for tool in tools.values())


def test_get_statistics_has_the_provenance(both):
    result = rows("get_statistics", country="DEU", metric="capacity", technology="solar", year=2024)
    (row,) = result["rows"]
    assert (row["value"], row["unit"], row["basis"], row["source"]) == (91.2, "GW", "mixed", "ember")
    (source,) = result["sources"]
    assert source["release"] == "2026-12-01"
    assert "CC-BY-4.0" in source["attribution"]
    assert "note" not in result


def test_compare_sources_explains_its_codes(both):
    result = rows("compare_sources", country="DEU", metric="capacity", year=2024)
    expected = ea.compare(country="DEU", metric="capacity", year=2024)
    assert [row["reasons"] for row in result["rows"]] == expected["reasons"].tolist()
    assert set(result["reason_codes"]) == {code for codes in expected["reasons"] for code in codes}
    assert [source["source"] for source in result["sources"]] == ["ember", "eia"]


def test_missing_is_null(both):
    result = rows("country_profile", country="DEU", year=2024)
    values = {row["technology"]: row for row in result["rows"]}
    assert values["lignite"]["generation_TWh"] == 78.88
    assert values["lignite"]["capacity_GW"] is None


def test_rows_are_limited(both):
    result = rows("get_statistics", country="DEU", limit=3)
    assert len(result["rows"]) == 3 < result["row_count"]
    assert "Cut to the first 3" in result["note"]


@pytest.mark.filterwarnings("ignore:No data")
def test_empty_result_is_explained(both):
    result = rows("get_statistics", country="KEN", technology="hard_coal")
    assert (
        result["rows"] == []
        and "There is data for 2023 to 2024 and these technologies: bio" in result["note"]
    )


def test_list_options(ember):
    result = rows("list_options", search="germ")
    assert result["countries"] == {"DEU": "Germany"}
    sources = {source["source"]: source for source in result["sources"]}
    assert sources["ember"]["last_year"] >= 2024
    assert sources["eia"]["release"] is None


def test_get_lcoe():
    (row,) = rows("get_lcoe", country="DEU", technology="gas_ccgt")["rows"]
    assert (row["value"], row["unit"]) == (96.21, "USD/MWh")


def test_errors_help(both):
    assert "Did you mean 'DEU'?" in error("get_statistics", country="Germany")
    assert "at least two" in error("compare_sources", sources=["ember"])
    assert "less than or equal to 1000" in error("get_statistics", limit=5000)


def test_tools_never_download(offline, monkeypatch):
    monkeypatch.setattr(cache, "_download", lambda *_: pytest.fail("a tool tried to download"))
    assert "energyalmanac update" in error("get_statistics", country="DEU")


def test_stdio(both):
    """The real command, in its own process."""
    code = "from energyalmanac.cli import main; main(['mcp'])"
    server = StdioServerParameters(command=sys.executable, args=["-c", code], env=dict(os.environ))
    result = call("compare_sources", server, country="DEU", metric="capacity", technology="solar", year=2024)
    (row,) = json.loads(result.content[0].text)["rows"]
    assert row["value_a"] == 91.2


def test_http(both):
    """The real command, reached over the network interface."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    code = f"from energyalmanac.cli import main; main(['mcp', '--http', '--port', '{port}'])"
    process = subprocess.Popen([sys.executable, "-c", code])
    try:
        for _ in range(300):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        result = call("country_profile", f"http://127.0.0.1:{port}/mcp", country="DEU", year=2024)
    finally:
        process.terminate()
        process.wait()
    assert json.loads(result.content[0].text)["row_count"] > 5


def test_formats(both):
    filters = {"country": "DEU", "metric": "generation", "year": 2024}
    (image,) = call("get_statistics", **filters, format="chart").content
    assert (image.type, image.mime_type) == ("image", "image/png")
    (table,) = call("get_statistics", **filters, format="csv").content
    assert table.text.startswith("country,year,")
