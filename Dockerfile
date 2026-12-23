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
RUN useradd --system app && mkdir /data && chown app /data
USER app
# The image is a snapshot. Build it again without the cache to get new data.
RUN energyalmanac update
EXPOSE 8080
CMD ["sh", "-c", "exec energyalmanac api --mcp --host 0.0.0.0 --port ${PORT:-8080}"]
