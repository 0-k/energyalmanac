"""MCP server that lets an AI assistant look up and compare the cached statistics.

Start it with ``energyalmanac mcp``, or with ``--http`` to serve clients over a network.
The tools are the functions in ``service``.
"""

import functools

from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from . import cache, service
from ._version import __version__

#: Bytes of one request. The longest useful list of countries needs about 2,000.
MAX_REQUEST_SIZE = 64 * 1024

server = MCPServer("energyalmanac", version=__version__, instructions=service.INSTRUCTIONS)


def _add_tool(function, title: str) -> None:
    """Register a read-only tool that shows the message of an expected error to the assistant."""

    @functools.wraps(function)
    def tool(*args, **kwargs):
        try:
            answer = function(*args, **kwargs)
        except cache.CacheEmptyError as error:
            raise ToolError(
                f"{error} The user has to do this, for example with: energyalmanac update"
            ) from error
        except (ValueError, TypeError, service.BusyError) as error:
            raise ToolError(str(error)) from error
        return Image(data=answer, format="png") if isinstance(answer, bytes) else answer

    annotations = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)
    # An answer can be JSON, CSV or an image, so there is no single output schema.
    server.tool(title=title, annotations=annotations, structured_output=False)(tool)


_add_tool(service.list_options, "List options")
_add_tool(service.get_statistics, "Get electricity statistics")
_add_tool(service.compare_sources, "Compare sources")
_add_tool(service.country_profile, "Show country profile")
_add_tool(service.get_lcoe, "Get levelised costs")


def run() -> None:
    """Serve one local client over stdio, with all sources in its user's cache."""
    service.allow_restricted = True
    server.run("stdio")


def http_app(host: str):
    """ASGI application with the server at ``/mcp``."""
    # Without sessions, the server can be restarted or run in several copies.
    return server.streamable_http_app(
        host=host, stateless_http=True, json_response=True, max_request_body_size=MAX_REQUEST_SIZE
    )


def run_http(host: str, port: int, **options) -> None:
    """Serve any number of clients at ``/mcp``, only with sources that may be redistributed.

    The options are those of :func:`energyalmanac.web.serve`.
    """
    from . import web  # not needed over stdio

    web.serve(http_app(host), host, port, **options)
