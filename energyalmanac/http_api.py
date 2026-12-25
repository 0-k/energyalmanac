"""HTTP API for other programs, with the same answers as the MCP server.

Start it with ``energyalmanac api``. It is read-only, has no authentication, and leaves out sources
that may not be redistributed.
"""

from typing import Annotated, Optional

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse, RedirectResponse, Response

from . import cache, service, web
from ._version import __version__

app = FastAPI(title="energyalmanac", version=__version__, description=service.INSTRUCTIONS)

# In a URL, several values are written as country=DEU&country=FRA.
Codes = Annotated[Optional[list[str]], Query()]


@app.exception_handler(ValueError)
@app.exception_handler(TypeError)
def _invalid_request(request, error) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.exception_handler(cache.CacheEmptyError)
def _no_data(request, error) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.exception_handler(service.BusyError)
def _busy(request, error) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=503, headers={"Retry-After": "10"})


def _respond(answer) -> Response:
    if isinstance(answer, bytes):
        return Response(answer, media_type="image/png")
    if isinstance(answer, str):
        headers = {"Content-Disposition": 'attachment; filename="energyalmanac.csv"'}
        return Response(answer, media_type="text/csv", headers=headers)
    return JSONResponse(answer)


@app.get("/", include_in_schema=False)
def home() -> Response:
    return RedirectResponse("/docs")


# Not in a worker thread, so that it also answers while all of them are busy.
@app.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
async def health() -> Response:
    """Whether the server runs and has data, for monitoring. It has no rate limit."""
    ready = bool(cache.releases("ember"))
    return JSONResponse({"status": "ok" if ready else "no data"}, status_code=200 if ready else 503)


@app.get("/options", description=service.list_options.__doc__)
def options(search: service.Search = None) -> dict:
    return service.list_options(search)


@app.get("/statistics", description=service.get_statistics.__doc__)
def statistics(
    country: Codes = None,
    metric: Codes = None,
    technology: Codes = None,
    year: Annotated[Optional[list[int]], Query()] = None,
    source: Annotated[list[str], Query()] = ["ember"],
    unit: service.Unit = None,
    top: service.Top = None,
    limit: service.Limit = 200,
    format: service.Format = "json",
) -> Response:
    return _respond(
        service.get_statistics(country, metric, technology, year, source, unit, top, limit, format)
    )


@app.get("/compare", description=service.compare_sources.__doc__)
def compare(
    country: Codes = None,
    metric: Codes = None,
    technology: Codes = None,
    year: Annotated[Optional[list[int]], Query()] = None,
    source: Annotated[list[str], Query(description="Two or more sources")] = ["ember", "eia"],
    limit: service.Limit = 200,
    format: service.TableFormat = "json",
) -> Response:
    return _respond(service.compare_sources(country, metric, technology, year, source, limit, format))


@app.get("/profile", description=service.country_profile.__doc__)
def profile(country: str, year: int, source: str = "ember", format: service.TableFormat = "json") -> Response:
    return _respond(service.country_profile(country, year, source, format))


@app.get("/lcoe", description=service.get_lcoe.__doc__)
def lcoe(
    country: Codes = None,
    technology: Codes = None,
    limit: service.Limit = 200,
    format: service.LcoeFormat = "json",
) -> Response:
    return _respond(service.get_lcoe(country, technology, limit, format))


def add_mcp(host: str) -> None:
    """Also serve the MCP server at ``/mcp``, so that one address is enough for both."""
    from . import mcp_server

    mcp_app = mcp_server.http_app(host)
    app.mount("/", mcp_app)
    app.router.lifespan_context = lambda _: mcp_app.router.lifespan_context(mcp_app)


def run(host: str, port: int, with_mcp: bool = False, **options) -> None:
    """Serve until interrupted. The options are those of :func:`energyalmanac.web.serve`."""
    if with_mcp:
        add_mcp(host)
    web.serve(app, host, port, **options)
