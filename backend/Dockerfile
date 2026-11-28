# Spectra backend + built viewer, for the EliteBook. Build from the repo root:
#   docker compose build        (see compose.yaml)

FROM node:24-slim AS viewer
WORKDIR /src/viewer
COPY viewer/package.json viewer/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY viewer/ ./
RUN npx vite build

FROM python:3.14-slim
# ieee-data: the vendor (OUI) lists, so vendors resolve without the internet.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ieee-data \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/src ./src
RUN pip install --no-cache-dir . && python -m compileall -q /usr/local/lib/python3.14/site-packages
COPY --from=viewer /src/viewer/dist /app/viewer

ENV SPECTRA_DATA=/data \
    SPECTRA_SCENES=/scenes \
    SPECTRA_VIEWER_DIST=/app/viewer \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
VOLUME ["/data"]
EXPOSE 8420
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8420/api/health', timeout=3).status == 200 else 1)"
CMD ["spectra-server"]
