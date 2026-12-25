"""How the HTTP API and the MCP server run on a network: rate limit, proxies and logs.

What a single request may ask for is limited in ``service``.
"""

import ipaddress
import time
import warnings
from collections import Counter
from typing import Optional

import uvicorn
from starlette.responses import JSONResponse

#: Requests in progress, including waiting ones. Further ones get status 503 at once.
MAX_CONNECTIONS = 100

#: Addresses that a proxy in front of the server can have. Clients on the internet never have them, so
#: they cannot pretend to be a proxy.
PRIVATE_NETWORKS = [
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
]


class RateLimit:
    """ASGI middleware that answers with status 429 after ``per_minute`` requests of a client in a minute.

    The counts are in memory, so every copy of the server counts for itself.
    """

    def __init__(self, app, per_minute: int):
        self.app = app
        self.per_minute = per_minute
        self.minute = 0
        self.counts = Counter()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["path"] != "/health":
            minute, seconds = divmod(int(time.monotonic()), 60)
            if minute != self.minute:
                self.minute = minute
                self.counts.clear()
            client = _client(scope)
            self.counts[client] += 1
            if self.counts[client] > self.per_minute:
                detail = f"More than {self.per_minute} requests per minute. Try again in {60 - seconds} s"
                headers = {"Retry-After": str(60 - seconds)}
                await JSONResponse({"detail": detail}, 429, headers)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _client(scope) -> str:
    """The address of the client. For IPv6 it is the /64 network, because one user has all of it."""
    host = scope["client"][0] if scope.get("client") else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if address.version == 4:
        return host
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((int(address), 64), strict=False))


def serve(
    app,
    host: str,
    port: int,
    rate_limit: Optional[int] = None,
    behind_proxy: bool = False,
    access_log: bool = True,
) -> None:
    """Serve an ASGI application until interrupted.

    Args:
        rate_limit: Requests per minute and client. ``None`` means no limit.
        behind_proxy: Take the address of the client from the ``X-Forwarded-For`` header, if the request
            comes from a private network.
        access_log: Log every request with the address of the client.
    """
    # The answers say so themselves, and in the log it would only be noise.
    warnings.filterwarnings("ignore", message="No data for this combination|Incomplete fuel data")
    uvicorn.run(
        app if rate_limit is None else RateLimit(app, rate_limit),
        host=host,
        port=port,
        proxy_headers=behind_proxy,
        forwarded_allow_ips=PRIVATE_NETWORKS,
        access_log=access_log,
        limit_concurrency=MAX_CONNECTIONS,
        timeout_graceful_shutdown=10,
    )
