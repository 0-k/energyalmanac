# MCP server and HTTP API

Both give the same answers from the same functions. They are read-only and need data in the cache first:
`energyalmanac update`. They only download anything if you [ask for it](#automatic-updates).

| | MCP server | HTTP API |
|---|---|---|
| For | AI assistants | Other programs, such as a modeling workflow |
| Install | `energyalmanac[mcp]` | `energyalmanac[api]` |
| Start | `energyalmanac mcp`, or `energyalmanac mcp --http` | `energyalmanac api` |
| Address | stdio, or `http://127.0.0.1:8000/mcp` | `http://127.0.0.1:8000`, documentation at `/docs` |

| MCP tool | HTTP path | Purpose |
|---|---|---|
| `list_options` | `/options` | Valid countries, technologies, metrics and sources |
| `get_statistics` | `/statistics` | Look up values and [calculated figures](figures.md), convert units, or rank countries with `top` |
| `compare_sources` | `/compare` | Compare sources and name possible causes of differences |
| `country_profile` | `/profile` | All technologies of one country and year |
| `get_lcoe` | `/lcoe` | [Levelised costs](lcoe.md) of new power plants. Needs no data in the cache |

## HTTP examples

```bash
curl "http://127.0.0.1:8000/statistics?country=DEU&country=FRA&metric=capacity&technology=solar&year=2024&unit=MW"
curl "http://127.0.0.1:8000/compare?country=ESP&metric=capacity&year=2024"
curl "http://127.0.0.1:8000/statistics?country=DEU&metric=emission_intensity&technology=total&year=2024"
curl "http://127.0.0.1:8000/statistics?metric=capacity&technology=solar&year=2024&top=10"
curl "http://127.0.0.1:8000/lcoe?country=DEU&technology=gas"
```

Every answer has `rows`, `row_count` and `sources` with release and attribution. If rows were cut, `note` says
so. Errors are JSON with a `detail` that suggests valid values: status 400 or 422 for a wrong request, 429 for too
many requests, and 503 if the cache is empty or the server is busy.

## Formats

`format` is `json` by default. Every format names the sources with their release and energyalmanac itself, so
please keep both citations when you use a result.

| Format | Available for | Citation |
|---|---|---|
| `json` | everything | `citation`, with details in `sources` |
| `csv` | statistics, compare, profile, LCOE | column `citation` in every row |
| `chart` | statistics, LCOE | at the bottom of the image |
| `waterfall` | statistics, LCOE | at the bottom of the image |
| `changes` | statistics | at the bottom of the image |

```bash
curl -o germany.csv "http://127.0.0.1:8000/statistics?country=DEU&year=2024&format=csv"
curl -o germany.png "http://127.0.0.1:8000/statistics?country=DEU&metric=generation&format=chart"
curl -o change.png "http://127.0.0.1:8000/statistics?country=DEU&metric=generation&year=2015&year=2025&format=waterfall"
```

- **CSV files are never cut.** More rows than `limit` give an error, because a file has no place for a note.
- **Charts are PNG images** with 1920 x 1080 pixels, for a 16:9 slide. They need a single metric. Several years
  give up to 8 lines, and a single year gives bars, or dots next to a table to compare two or three
  countries or sources. There is room for 30 rows, and more than 20 are dots instead of bars. Exactly two years of
  more than 8 countries give two dots for each country.
- **Charts of a share for all 27 EU countries** have a row for the EU. energyalmanac calculates it from the sums of
  all countries, so it is not the average of their shares.
- **Waterfall charts** show how parts add up. With `/statistics`, they show which technologies explain the change in
  capacity, generation or emissions between two years. They need one country, one source and exactly two years, and
  always show all technologies. energyalmanac calculates the changes, and the chart says so. There is no chart if fuel
  data is incomplete or the technologies do not add up to the total. If a source does not split fossil fuels, they
  are one step. The format `changes` leaves out the bars of the two totals and names them below the title, so that
  small changes stay readable. With `/lcoe`, they show the cost parts of a single plant.
- **Several countries over several years** give only the total of each country if you name no technology, in JSON
  and charts. The `note` says so. For a breakdown, name technologies, or request a single country or year. Shares,
  capacity factors and similar figures, and CSV files, keep all technologies.
- **Provisional values** are marked in charts: the latest year of each source has hollow dots and is named below the
  title.
- **Otherwise, without a technology**, a chart shows nine that add up to the total, or what suits a calculated figure. For lines, the two smallest are added
  up, and the label names both.
- **Gaps are not zero.** A missing year is a gap in the line, and a missing bar says "no data".

## Both on one address

`energyalmanac api --mcp` serves the HTTP API and, at `/mcp`, the MCP server. It needs `energyalmanac[api,mcp]`.

## Automatic updates

They are off by default. With `--update-days 30`, a server downloads data that is older than 30 days, when it
starts and once a day while it runs:

```bash
energyalmanac api --update-days 30
```

If a download fails, the server keeps the data it has and tries again a day later. Every answer names the release
it used. Ember's file host asks crawlers to stay away, so choose a long interval; the files change about twice a
month.

## Running remotely

[hosting.md](hosting.md) has a container and a guide for Google Cloud Run.

Use `--host 0.0.0.0` to accept connections from other machines. On the default address, the MCP server
rejects requests that were made to a public host name, also through a proxy on the same machine.

- **No login.** The data is public, but anyone who reaches the server can use it. HTTPS belongs into the proxy or
  platform in front of it.
- **Limits** that always apply are in [the next section](#limits). A rate limit is optional.
- **IRENA data is never served over HTTP**, because its terms bar redistribution. This also applies to
  `127.0.0.1`.
- **Assistants in the cloud need a public HTTPS address.** This includes Claude's custom connectors, which also
  work in [Claude for PowerPoint](https://claude.com/docs/office-agents/connectors-and-skills).
- **New data** appears after `energyalmanac update` on the server, without a restart.

| Option | Effect |
|---|---|
| `--rate-limit 120` | At most 120 requests per minute from one client, then status 429 |
| `--behind-proxy` | Take the client's address from the `X-Forwarded-For` header, if a proxy in a private network sent it. Without this, all clients behind a proxy share one rate limit |
| `--no-access-log` | Do not log requests. The log has IP addresses |

`/health` answers with status 200 if the server has data. It is for monitoring and has no rate limit.

## Limits

They keep one request, or many at once, from blocking the server or filling its memory.

| Limit | Value |
|---|---|
| Rows of an answer | 1,000 |
| Values of one filter | 300 different ones, each up to 100 characters |
| Size of a comparison | 2,000 country-years, such as all countries for one year or one country for all years |
| Calculated figures | 1,500 figures times countries times sources, such as 6 for all countries from one source |
| Calculations at the same time | 1. Others wait up to 10 seconds, and then get status 503 |
| Open connections | 100 |
| Size of an MCP request | 64 KiB |
