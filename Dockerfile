# syntax=docker/dockerfile:1

# Multi-arch: amd64 y arm64 (Raspberry Pi 4/5)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Menos arenas de malloc = menos RAM residente con varios hilos (límite de 256 MB)
    MALLOC_ARENA_MAX=2 \
    TZ=Europe/Madrid \
    PROFILE=docker \
    DB_DIR=/app/data \
    LOG_DIR=/app/logs

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install . && rm -rf /root/.cache

RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin app && \
    mkdir -p /app/data /app/logs && \
    chown -R app:app /app/data /app/logs

USER app

# Sano = el monitor completó un ciclo hace menos de 3 intervalos (+2 min).
HEALTHCHECK --interval=60s --timeout=10s --start-period=300s --retries=3 \
    CMD ["python", "-m", "wallapop_bot.healthcheck"]

# exec form: python es PID 1 y recibe SIGTERM para cerrar limpio
CMD ["python", "-m", "wallapop_bot"]
