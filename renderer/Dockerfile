# Rendering service: FFmpeg + a small FastAPI app. Reachable only on the internal Compose network.
FROM python:3.12.16-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# FFmpeg from Debian; DejaVu fonts (open licence) for captions and thumbnails.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 1000 renderer \
 && useradd --system --uid 1000 --gid renderer --home-dir /app --shell /usr/sbin/nologin renderer \
 && mkdir -p /work && chown renderer:renderer /work

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app

# --- test stage: `docker build --target test renderer/` runs the unit tests in the image ---
FROM base AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY tests ./tests
USER renderer
RUN python -m pytest -q tests

# --- runtime stage ---
FROM base AS runtime
USER renderer
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
