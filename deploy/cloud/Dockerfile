# Hosted, multi-user Finviz MCP server. Build from the repository root:
#   docker build -f deploy/cloud/Dockerfile -t finviz-mcp-cloud .
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LOG_LEVEL=INFO

WORKDIR /app

COPY requirements.txt pyproject.toml README.md README_ja.md LICENSE MANIFEST.in ./
COPY src/ ./src/
COPY deploy/cloud/requirements.txt ./cloud-requirements.txt
RUN pip install -r requirements.txt -r cloud-requirements.txt \
    && pip install --no-deps .

COPY deploy/cloud/finviz_cloud/ ./finviz_cloud/

RUN useradd --uid 10001 --no-create-home app
USER app

# Cloud Run sets PORT. Proxy headers let the app see the public https URL.
CMD exec uvicorn --factory finviz_cloud.app:create_app \
    --host 0.0.0.0 --port "${PORT:-8080}" \
    --proxy-headers --forwarded-allow-ips="*" --no-access-log
