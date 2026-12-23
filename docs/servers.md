# MCP server and HTTP API

Both give the same answers from the same functions. They are read-only, never download anything, and need
data in the cache first: `energyalmanac update`.

| | MCP server | HTTP API |
|---|---|---|
| For | AI assistants | Other programs, such as a modeling workflow |
| Install | `energyalmanac[mcp]` | `energyalmanac[api]` |
| Start | `energyalmanac mcp`, or `energyalmanac mcp --http` | `energyalmanac api` |
| Address | stdio, or `http://127.0.0.1:8000/mcp` | `http://127.0.0.1:8000`, documentation at `/docs` |

| MCP tool | HTTP path | Purpose |
|---|---|---|
| `list_options` | `/options` | Valid countries, technologies, metrics and sources |
| `get_statistics` | `/statistics` | Look up values, optionally converted to another unit |
| `compare_sources` | `/compare` | Compare sources and name possible causes of differences |
| `country_profile` | `/profile` | All technologies of one country and year |

## HTTP examples

```bash
curl "http://127.0.0.1:8000/statistics?country=DEU&country=FRA&metric=capacity&technology=solar&year=2024&unit=MW"
curl "http://127.0.0.1:8000/compare?country=ESP&metric=capacity&year=2024"
```

Every answer has `rows`, `row_count` and `sources` with release and attribution. If rows were cut, `note` says
so. Errors are JSON with a `detail` that suggests valid values: status 400 or 422 for a wrong request, and 503
if the cache is empty.

## Running remotely

Use `--host 0.0.0.0` to accept connections from other machines. On the default address, the MCP server
rejects requests that were made to a public host name, also through a proxy on the same machine.

- **No login and no rate limit.** The data is public, but anyone who reaches the server can use it. HTTPS and
  limits belong into the proxy or platform in front of it.
- **IRENA data is never served over HTTP**, because its terms bar redistribution. This also applies to
  `127.0.0.1`.
- **New data** appears after `energyalmanac update` on the server, without a restart.
