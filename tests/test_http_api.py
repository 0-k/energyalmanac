import pytest
from fastapi.testclient import TestClient

from energyalmanac import http_api, service

client = TestClient(http_api.app)


def test_answers_are_those_of_the_service(both):
    filters = {"country": "DEU", "metric": "capacity", "year": 2024}
    assert client.get("/statistics", params=filters).json() == service.get_statistics(**filters)
    assert client.get("/compare", params=filters).json() == service.compare_sources(**filters)
    assert client.get("/options").json() == service.list_options()
    profile = {"country": "DEU", "year": 2024}
    assert client.get("/profile", params=profile).json() == service.country_profile(**profile)


def test_several_values_and_unit(both):
    url = "/statistics?country=DEU&country=KEN&metric=capacity&technology=wind&year=2024&unit=MW"
    rows = client.get(url).json()["rows"]
    assert [row["country"] for row in rows] == ["DEU", "KEN"]
    assert {row["unit"] for row in rows} == {"MW"}


@pytest.mark.parametrize(
    "url, status, message",
    [
        ("/statistics?country=Germany", 400, "Did you mean 'DEU'?"),
        ("/statistics?metric=capacity&unit=TWh", 400, "Cannot convert"),
        ("/compare?source=ember", 400, "at least two"),
        ("/statistics?limit=5000", 422, "less than or equal to 1000"),
    ],
)
def test_errors_help(both, url, status, message):
    response = client.get(url)
    assert response.status_code == status
    assert message in response.text


def test_empty_cache(offline):
    response = client.get("/statistics")
    assert response.status_code == 503
    assert "energyalmanac.update" in response.json()["detail"]


def test_read_only():
    methods = {method for route in http_api.app.openapi()["paths"].values() for method in route}
    assert methods == {"get"}


def test_formats(both):
    url = "/statistics?country=DEU&metric=generation&year=2024"
    image = client.get(url + "&format=chart")
    assert image.headers["content-type"] == "image/png" and image.content.startswith(b"\x89PNG")
    table = client.get(url + "&format=csv")
    assert table.headers["content-type"].startswith("text/csv")
    assert table.text.startswith("country,year,")
    assert client.get(url + "&format=pdf").status_code == 422


def test_one_address_for_both_servers(both, monkeypatch):
    """The HTTP API at the usual paths, and the MCP server at /mcp."""
    app = http_api.FastAPI()
    app.include_router(http_api.app.router)
    monkeypatch.setattr(http_api, "app", app)
    http_api.add_mcp("0.0.0.0")
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "get_statistics",
            "arguments": {"country": "DEU", "metric": "demand", "year": 2024},
        },
    }
    with TestClient(app) as both_servers:
        assert both_servers.get("/options").json() == service.list_options()
        response = both_servers.post(
            "/mcp", json=request, headers={"Accept": "application/json, text/event-stream"}
        )
    assert "518.089" in response.text
