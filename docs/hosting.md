# Hosting

How to run one public address for both the HTTP API and the MCP server (at `/mcp`). Nothing is deployed yet.
Where, by whom and for how much are open decisions in the [design document](design.md).

## The container

The [Dockerfile](../Dockerfile) installs the package and downloads the Ember and EIA data during the build. The
running container needs no storage, no secrets and no outgoing connections, and it does not run as root. IRENA data
is never inside.

```bash
docker build -t energyalmanac .
docker run --rm -p 8080:8080 energyalmanac
curl "http://127.0.0.1:8080/statistics?country=DEU&metric=emission_intensity&technology=total&year=2024"
```

**To update the data**, build again with `--no-cache` and deploy the result. Monthly is enough. Ember's file host asks
crawlers to stay away, so ask Ember before you automate this. A bad download fails the build, and the old version
stays online.

Measured on 2026-12-23 with 1 CPU and 1 GiB:

| | |
|---|---|
| Image | 223 MB compressed |
| Start | 2.6 s until the first answer |
| Lookup, ranking or comparison for one year | below 0.4 s |
| Chart | 0.7 s |
| Memory | 330 MB at the start, at most 810 MB with 16 requests at once |
| Throughput | 8 requests per second, with one in six a chart |

## Google Cloud Run

The recommendation, because it costs nothing while nobody uses it. These commands need a project with billing. First
as a private service:

```bash
gcloud run deploy energyalmanac --source . --region europe-west1 \
  --cpu 1 --memory 1Gi --concurrency 8 --min-instances 0 --max-instances 1 --timeout 60 \
  --no-allow-unauthenticated
gcloud run services proxy energyalmanac --region europe-west1 --port 8080
```

The second command makes it available on your own machine at `http://127.0.0.1:8080`. When it works, repeat the
first one with `--allow-unauthenticated` to make it public. The MCP address for Claude is then the service URL followed
by `/mcp`.

Before it is public:

1. **Set a budget alert.** It sends a message, but it does not stop the service.
2. **Keep `--max-instances 1`.** It is the limit on computing cost. If more requests come than one instance can take,
   some wait or fail.
3. **Decide about request logs.** They contain IP addresses, so a public service needs a privacy notice, and a short
   retention period is sensible.
4. **Name a contact** for errors in the data.

The servers have no login and no limit per user. If someone overuses the service, put a gateway with rate limits in
front of it, or take it offline with `gcloud run services delete energyalmanac --region europe-west1`.

## Cost estimate

From the prices in US dollars for request-based billing in a Tier 1 region such as `europe-west1` (stored copies from
October 2026, so check them before you decide): [Cloud Run](https://cloud.google.com/run/pricing),
[network](https://cloud.google.com/vpc/network-pricing) and
[Artifact Registry](https://cloud.google.com/artifact-registry/pricing).

| | Price | Free per month |
|---|---|---|
| CPU | $0.000024 per vCPU-second | 180,000 |
| Memory | $0.0000025 per GiB-second | 360,000 |
| Requests | $0.40 per million | 2 million |
| Data transfer | $0.12 per GiB | 1 GiB |
| Image storage | about $0.10 per GiB and month | 0.5 GiB |

| Case | Assumption | Per month |
|---|---|---|
| Early use | 1,000 requests per day at 0.3 s and 20 kB | $0 |
| Busy | 10,000 requests per day at 0.3 s and 20 kB | about $1, for data transfer |
| One instance busy all the time | 730 hours | about $65, plus data transfer |

**Data transfer has no limit.** In the last case it can cost more than the computing: at 1 MB per second it would be
about 2,500 GiB or $300 per month. This is why a public service needs the budget alert and somebody who reads it.
