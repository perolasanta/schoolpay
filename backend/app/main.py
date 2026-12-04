# ============================================================
# app/main.py
#
# The entry point for the entire backend.
# This is where FastAPI is created and configured.
#
# What this file does:
# - Creates the FastAPI app instance
# - Adds CORS middleware (allows React frontend to call us)
# - Registers all routes under /api/v1
# - Adds a /health endpoint for Docker healthchecks
# - Adds global error handlers for clean error responses
# ============================================================

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from contextlib import asynccontextmanager
import logging
import os
import time

from app.core.config import settings
from app.core.database import check_db_connection, supabase_admin
from app.api.v1.router import api_router

import asyncio
from app.services.notification_service import overdue_scheduler_loop, get_http_client
from app.services.subscription_service import subscription_scheduler_loop
from app.services.demo_school_service import demo_reset_scheduler_loop
from app.utils.seed_demo_school import seed_demo_school as seed_demo_school_util
from app.core.sentry import init_sentry
from sentry_sdk.integrations.asgi import SentryAsgiMiddleware


init_sentry()

def configure_logging() -> None:
    """Configure app logging without allowing HTTP wire-level header logs."""
    default_level = logging.INFO if settings.is_production else logging.DEBUG
    requested_level = os.environ.get("LOG_LEVEL", "").strip().upper()
    level = getattr(logging, requested_level, default_level)
    if not isinstance(level, int):
        level = default_level

    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logging.getLogger().setLevel(level)

    # Authorization headers may contain Supabase or Paystack credentials.
    # Keep these client/protocol loggers quiet even when LOG_LEVEL=DEBUG.
    for noisy_logger in ("httpx", "httpcore", "hpack", "h2"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)


configure_logging()
logger = logging.getLogger(__name__)


# ── Startup / Shutdown ───────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs on startup and shutdown."""
    # Startup
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info(f"Environment: {settings.ENVIRONMENT}")

    db_ok = await check_db_connection()
    if db_ok:
        logger.info("✅ Database connection OK")
    else:
        logger.error("❌ Database connection FAILED — check SUPABASE_URL and keys")

    if settings.DEMO_AUTO_SEED_ON_STARTUP:
        try:
            seed_demo_school_util(ensure_demo_user=True)
            logger.info("✅ Demo school seed check complete (startup)")
        except Exception as exc:
            logger.error("Demo seed on startup failed: %s", exc)

    # Start background schedulers only when explicitly enabled. Staging
    # sets SCHEDULERS_ENABLED=false so it can never send reminders or
    # reset demo schools on a timer.
    stop_event = asyncio.Event()
    scheduler_task = None
    if settings.SCHEDULERS_ENABLED:
        scheduler_task = asyncio.create_task(overdue_scheduler_loop(stop_event))
        logger.info("✅ Overdue scheduler started (weekdays 8AM Lagos time)")
        asyncio.create_task(subscription_scheduler_loop(stop_event))
        logger.info("✅ Subscription scheduler started (runs daily)")
        asyncio.create_task(demo_reset_scheduler_loop(stop_event))
        logger.info("✅ Demo reset scheduler started (runs daily)")
    else:
        logger.info("⏸ Schedulers disabled (SCHEDULERS_ENABLED=false)")

    yield

    # Shutdown — stop scheduler and close HTTP client cleanly
    stop_event.set()
    if scheduler_task is not None:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass

    client = get_http_client()
    if not client.is_closed:
        await client.aclose()
        logger.info("HTTP client closed")

    logger.info("Shutting down SchoolPay API")

# ── Create App ───────────────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "SchoolPay — Fee Management & Payment Automation for Nigerian Schools. "
        "Multi-tenant SaaS backend."
    ),
    docs_url="/docs" if not settings.is_production else None,   # Hide Swagger in prod
    redoc_url="/redoc" if not settings.is_production else None,
    lifespan=lifespan,
)


# ── CORS Middleware ──────────────────────────────────────────
# LEARNING NOTE: CORS tells browsers which frontend URLs are
# allowed to call this API. Without this, the browser blocks
# requests from your React app.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(SentryAsgiMiddleware)



# ── Request timing middleware ────────────────────────────────
@app.middleware("http")
async def add_request_timing(request: Request, call_next):
    """Logs how long each request takes. Useful for finding slow endpoints."""
    start = time.time()
    response = await call_next(request)
    duration = (time.time() - start) * 1000
    logger.info(f"{request.method} {request.url.path} → {response.status_code} ({duration:.1f}ms)")
    return response


# ── Global error handlers ────────────────────────────────────
@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """
    When Pydantic validation fails (e.g. missing required field),
    return a clean JSON error instead of the default ugly response.
    """
    errors = []
    for error in exc.errors():
        field = " → ".join(str(e) for e in error["loc"])
        errors.append(f"{field}: {error['msg']}")

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "message": "Validation error",
            "detail": errors,
        },
    )


@app.exception_handler(Exception)
async def global_error_handler(request: Request, exc: Exception):
    """Catch-all for unexpected errors. Never expose stack traces in production."""
    logger.error(f"Unhandled error on {request.method} {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "message": "An unexpected error occurred. Please try again.",
        },
    )


# ── Routes ───────────────────────────────────────────────────
app.include_router(api_router, prefix=settings.API_PREFIX)


# ── Health check ─────────────────────────────────────────────
READINESS_TIMEOUT_SECONDS = 2.5


@app.get("/health", tags=["Health"])
async def health():
    """Liveness only: process is up and the event loop responds.

    The environment name is safe to expose (it contains no secrets) and
    lets the frontends show a STAGING banner outside production.
    """
    return {"status": "ok", "environment": settings.ENVIRONMENT}


@app.get("/health/db", tags=["Health"])
async def health_db():
    """Readiness: check Supabase with a strict upper time bound."""
    def _ping():
        return supabase_admin.table("schools").select("id").limit(1).execute()

    try:
        await asyncio.wait_for(asyncio.to_thread(_ping), timeout=READINESS_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return JSONResponse({"status": "degraded", "db": "timeout"}, status_code=503)
    except Exception:
        return JSONResponse({"status": "degraded", "db": "error"}, status_code=503)
    return {"status": "ok", "db": "ok"}


@app.get("/", tags=["Health"])
async def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
    }
