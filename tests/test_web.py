"""Limits that keep a public server usable."""

import threading

import pytest
from fastapi.testclient import TestClient
from starlette.responses import PlainTextResponse
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from energyalmanac import http_api, mcp_server, service, web

client = TestClient(http_api.app)


@pytest.fixture
def clock(monkeypatch):
    """A time that only moves when a test sets it."""
    now = [600.0]
    monkeypatch.setattr(web.time, "monotonic", lambda: now[0])
    return now


def limited(address, per_minute=2, app=None):
    app = app or web.RateLimit(PlainTextResponse("answer"), per_minute)
    return TestClient(app, client=(address, 1234))


def test_rate_limit_is_per_client_and_minute(clock):
    app = web.RateLimit(PlainTextResponse("answer"), 2)
    first, second = limited("203.0.113.1", app=app), limited("203.0.113.2", app=app)
    clock[0] = 645.0
    assert [first.get("/options").status_code for _ in range(3)] == [200, 200, 429]
    response = first.get("/options")
    assert response.headers["Retry-After"] == "15" and "2 requests per minute" in response.json()["detail"]
    assert second.get("/options").status_code == 200
    clock[0] = 660.0
    assert first.get("/options").status_code == 200
    assert len(app.counts) == 1  # Old clients do not fill the memory.


def test_health_has_no_rate_limit(clock):
    assert {limited("203.0.113.1").get("/health").status_code for _ in range(5)} == {200}


@pytest.mark.parametrize(
    "address, counted",
    [
        ("203.0.113.1", "203.0.113.1"),
        ("::ffff:203.0.113.1", "203.0.113.1"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("testclient", "testclient"),
    ],
)
def test_client_address(address, counted):
    assert web._client({"client": (address, 1)}) == counted


@pytest.mark.parametrize(
    "peer, forwarded, expected",
    [
        ("172.18.0.2", "203.0.113.9", "203.0.113.9"),
        # A client can send the header too, but the proxy adds the real address at the end.
        ("172.18.0.2", "198.51.100.1, 203.0.113.9", "203.0.113.9"),
        ("169.254.169.126", "198.51.100.1, 203.0.113.9", "203.0.113.9"),
        # Without a proxy, the header is only a claim.
        ("203.0.113.9", "198.51.100.1", "203.0.113.9"),
    ],
)
def test_forwarded_address_cannot_be_faked(peer, forwarded, expected):
    async def show(scope, receive, send):
        await PlainTextResponse(web._client(scope))(scope, receive, send)

    app = ProxyHeadersMiddleware(show, web.PRIVATE_NETWORKS)
    response = TestClient(app, client=(peer, 1)).get("/", headers={"X-Forwarded-For": forwarded})
    assert response.text == expected


def test_health(both):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.head("/health").status_code == 200


def test_health_without_data(offline):
    assert client.get("/health").status_code == 503


def test_large_comparisons_are_refused(both, monkeypatch):
    monkeypatch.setattr(service, "MAX_COUNTRY_YEARS", 1)
    response = client.get("/compare")
    assert response.status_code == 400 and "Choose a year" in response.json()["detail"]
    assert client.get("/compare?country=DEU&year=2024").status_code == 200


def test_many_figures_at_once_are_refused(both):
    names = service.schema.figures()["figure"]
    figures = names[~names.str.contains("growth|country")].tolist()[:10]
    with pytest.raises(ValueError, match="10 calculated figures"):
        service.get_statistics(metric=figures)
    assert service.get_statistics("DEU", figures)["row_count"] > 10


def test_repeated_values_count_once(both):
    once = service.get_statistics("DEU", "capacity", year=2024)
    repeated = service.get_statistics(
        ["DEU"] * 1000, ["capacity"] * 1000, year=[2024] * 1000, source=["ember"] * 9
    )
    assert repeated == once


@pytest.mark.parametrize(
    "filters, message",
    [
        ({"country": "x" * 101}, "at most 100 characters"),
        ({"unit": "MW/" * 100}, "at most 100 characters"),
        ({"year": list(range(301))}, "at most 300 values"),
    ],
)
def test_oversized_filters_are_refused(both, filters, message):
    with pytest.raises(ValueError, match=message) as error:
        service.get_statistics(**filters)
    assert len(str(error.value)) < 200


def test_busy_server_says_so(both, monkeypatch):
    monkeypatch.setattr(service, "MAX_WAIT_SECONDS", 0.01)
    monkeypatch.setattr(service, "_calculating", threading.Lock())
    with service._calculating:
        response = client.get("/statistics?country=DEU")
        assert response.status_code == 503 and response.headers["Retry-After"]
        assert client.get("/health").status_code == 200
    assert client.get("/statistics?country=DEU").status_code == 200
    assert client.get("/statistics?country=Germany").status_code == 400
    assert client.get("/statistics?country=DEU").status_code == 200  # An error releases its place.


def test_large_mcp_requests_are_refused():
    with TestClient(mcp_server.http_app("0.0.0.0")) as server:
        response = server.post("/mcp", content=b"x" * (mcp_server.MAX_REQUEST_SIZE + 1))
    assert response.status_code == 413
