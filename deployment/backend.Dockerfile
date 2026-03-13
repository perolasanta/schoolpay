# backend/Dockerfile
#
# Multi-stage build:
#   Stage 1 (builder) — installs dependencies into a clean venv
#   Stage 2 (runtime) — copies only the venv, no build tools in final image
#
# Result: ~200MB image instead of ~800MB

# ── Stage 1: builder ─────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# System deps needed to compile some Python packages (e.g. psycopg2)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Create venv inside /build/venv
RUN python -m venv /build/venv
ENV PATH="/build/venv/bin:$PATH"

# Install Python deps first (layer cache — only rebuilds if requirements change)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime ─────────────────────────────────────────
FROM python:3.12-slim AS runtime

# Non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser appuser

WORKDIR /app

# Only runtime system libs (no gcc etc.)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy venv from builder — no pip, no build tools
COPY --from=builder /build/venv /app/venv
ENV PATH="/app/venv/bin:$PATH"

# Copy application code
COPY --chown=appuser:appuser backend/app /app/app

# Drop to non-root
USER appuser

# Expose FastAPI port (NGINX proxies to this)
EXPOSE 8000

# Health check — Docker and NGINX both use this
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Production server: gunicorn managing uvicorn workers
# 4 workers = good for a 2-4 vCPU VPS
# --preload loads the app once then forks — saves memory
CMD ["gunicorn", "app.main:app", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     "--workers", "4", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "120", \
     "--keepalive", "5", \
     "--preload", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
