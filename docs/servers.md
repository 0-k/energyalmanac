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

## Formats

`format` is `json` by default. Every format names the sources with their release and energyalmanac itself, so
please keep both citations when you use a result.

| Format | Available for | Citation |
|---|---|---|
| `json` | everything | `citation`, with details in `sources` |
| `csv` | statistics, compare, profile | column `citation` in every row |
| `chart` | statistics | at the bottom of the image |

```bash
curl -o germany.csv "http://127.0.0.1:8000/statistics?country=DEU&year=2024&format=csv"
curl -o germany.png "http://127.0.0.1:8000/statistics?country=DEU&metric=generation&format=chart"
```

- **CSV files are never cut.** More rows than `limit` give an error, because a file has no place for a note.
- **Charts are PNG images** with 1920 x 1080 pixels, for a 16:9 slide. They need a single metric. Several years
  give up to 8 lines, and a single year gives bars.
- **Without a technology**, a chart shows nine that add up to the total. For lines, the two smallest are added
  up, and the label names both.
- **Gaps are not zero.** A missing year is a gap in the line, and a missing bar says "no data".

## Running remotely

Use `--host 0.0.0.0` to accept connections from other machines. On the default address, the MCP server
rejects requests that were made to a public host name, also through a proxy on the same machine.

- **No login and no rate limit.** The data is public, but anyone who reaches the server can use it. HTTPS and
  limits belong into the proxy or platform in front of it.
- **IRENA data is never served over HTTP**, because its terms bar redistribution. This also applies to
  `127.0.0.1`.
- **Assistants in the cloud need a public HTTPS address.** This includes Claude's custom connectors, which also
  work in [Claude for PowerPoint](https://claude.com/docs/office-agents/connectors-and-skills).
- **New data** appears after `energyalmanac update` on the server, without a restart.
