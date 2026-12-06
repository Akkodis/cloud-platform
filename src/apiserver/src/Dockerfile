# syntax=docker/dockerfile:1
FROM python:3.13-slim

# Unbuffered logs, no .pyc writes, no pip cache.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install the exact resolved dependency set first for reproducible builds and
# better layer caching (requirements.txt carries the compatible ranges).
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

# Run as an unprivileged user.
RUN groupadd --system --gid 1000 app \
    && useradd --system --uid 1000 --gid app --home-dir /app app

COPY --chown=app:app . .

USER app

EXPOSE 5000

# Dependency-free liveness probe (see openapi_server/controllers/health_controller.py).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5000/api/v1/health', timeout=4).status==200 else 1)"

CMD ["python", "-m", "openapi_server"]
