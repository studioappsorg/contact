# Build from the repository root:  docker build -f server/Dockerfile .

# 1. The web app
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2. The server, serving the API and the web app
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CLIENTSTUDIO_DATA_DIR=/data \
    CLIENTSTUDIO_WEB_DIR=/app/web

RUN useradd --system --uid 10001 --home-dir /app clientstudio
WORKDIR /app

COPY server/pyproject.toml server/README.md ./server/
COPY server/clientstudio ./server/clientstudio
RUN pip install --no-cache-dir ./server && mkdir -p /data && chown clientstudio /data
COPY --from=web /web/dist ./web

USER clientstudio
VOLUME ["/data"]
EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import os, urllib.request; b=os.environ.get('CLIENTSTUDIO_BASE_PATH','/').strip('/'); urllib.request.urlopen('http://127.0.0.1:8090/' + (b + '/' if b else '') + 'api/v1/health')"

CMD ["clientstudio", "serve", "--host", "0.0.0.0", "--port", "8090"]
