# backend/Dockerfile
#
# Multi-stage build.
# Stage 1 (builder): installs all deps into an isolated venv.
# Stage 2 (runtime): copies only the venv — no gcc, no pip, no build tools.
#
# Result: ~180MB image vs ~800MB single-stage.

# ── Stage 1: builder ─────────────────────────────────────────
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

#RUN python -m venv /venv
#ENV PATH="/venv/bin:$PATH"

# Copy requirements first — layer cache means this only reruns when
# requirements.txt changes, not on every code change.
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir --target /build/packages -r requirements.txt


# ── Stage 2: runtime ─────────────────────────────────────────
FROM python:3.12-slim AS runtime

RUN groupadd -r appuser && useradd -r -g appuser -m -d /home/appuser appuser

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder — the only thing we need from stage 1
#COPY --from=builder /build/packages /app/packages
#ENV PYTHONPATH="/app/packages:$PYTHONPATH"

# Look inside /build/packages/bin/ instead of /usr/local/bin/
COPY --from=builder /build/packages/bin/gunicorn /usr/local/bin/gunicorn
COPY --from=builder /build/packages/bin/uvicorn /usr/local/bin/uvicorn

# This copies the actual library files
COPY --from=builder /build/packages /usr/local/lib/python3.12/site-packages

# Copy application source
COPY --chown=appuser:appuser . .

# Ensure Python looks in the site-packages folder we just populated
ENV PYTHONPATH=/usr/local/lib/python3.12/site-packages
ENV HOME=/home/appuser

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# gunicorn manages 4 uvicorn workers.
# --preload: app loaded once in master process, forked to workers — saves RAM.
# Never use uvicorn directly in production.
CMD ["gunicorn", "app.main:app", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     "--workers", "4", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "120", \
     "--keep-alive", "5", \
     "--preload", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
