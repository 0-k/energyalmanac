# HTTP API and MCP server (at /mcp) in one container, with the data inside. See docs/hosting.md.
# The full image has git, which pip needs until energyunits is on PyPI.
FROM python:3.13 AS build
WORKDIR /source
COPY pyproject.toml README.md LICENSE ./
COPY energyalmanac energyalmanac
RUN python -m venv /app && /app/bin/pip install --no-cache-dir ".[api,mcp]"

FROM python:3.13-slim
COPY --from=build /app /app
ENV PATH=/app/bin:$PATH ENERGYALMANAC_CACHE_DIR=/data MPLCONFIGDIR=/tmp PYTHONUNBUFFERED=1
# Return memory to the system after every calculation. Without this, the server grows to more than twice the size.
ENV ARROW_DEFAULT_MEMORY_POOL=system MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=100000
RUN useradd --system app && mkdir /data && chown app /data
USER app
# The image is a snapshot. Build it again without the cache to get new data.
RUN energyalmanac update
EXPOSE 8080
HEALTHCHECK --interval=30s --start-period=10s CMD ["python", "-c", "import os, urllib.request as r; r.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/health', timeout=5)"]
# It must be behind a proxy that adds HTTPS. See docs/hosting.md for the limits.
CMD ["sh", "-c", "exec energyalmanac api --mcp --host 0.0.0.0 --port ${PORT:-8080} --behind-proxy --rate-limit ${RATE_LIMIT:-120} --no-access-log"]
