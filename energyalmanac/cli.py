"""Command line: ``energyalmanac update``, ``import-irena``, ``mcp`` and ``api``."""

import argparse
import sys

from . import cache
from ._version import __version__


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(prog="energyalmanac", description="National electricity statistics.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    update = commands.add_parser("update", help="download the current data")
    update.add_argument("source", nargs="*", help="one or more sources (default: all)")
    irena = commands.add_parser("import-irena", help="add IRENASTAT files that you downloaded")
    irena.add_argument("file", nargs="+", help="CSV files, see docs/irena.md")
    mcp = commands.add_parser("mcp", help="run the MCP server, by default for one client over stdio")
    mcp.add_argument("--http", action="store_true", help="serve over HTTP at /mcp instead")
    api = commands.add_parser("api", help="run the HTTP API")
    for server in (mcp, api):
        server.add_argument("--host", default="127.0.0.1", help="HTTP address (default: %(default)s)")
        server.add_argument("--port", type=int, default=8000, help="HTTP port (default: %(default)s)")
    options = parser.parse_args(arguments)

    if options.command in {"update", "import-irena"}:
        try:
            if options.command == "import-irena":
                print(f"irena: release {cache.load_irena(*options.file)}")
            else:
                for source in options.source or cache.DOWNLOADABLE:
                    print(f"{source}: release {cache.update(source)}")
        except (ValueError, OSError) as error:
            parser.exit(2, f"{error}\n")
        return 0

    try:
        if options.command == "api":
            from . import http_api

            http_api.run(options.host, options.port)
        else:
            from . import mcp_server

            if options.http:
                mcp_server.run_http(options.host, options.port)
            else:
                mcp_server.run()
    except ModuleNotFoundError as error:
        if error.name not in {"fastapi", "matplotlib", "mcp", "mcp_types", "pydantic", "uvicorn"}:
            raise
        print(f"This needs an extra: pip install 'energyalmanac[{options.command}]'", file=sys.stderr)
        return 1
    return 0
