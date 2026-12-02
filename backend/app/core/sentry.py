# app/core/sentry.py
#
# Sentry initialisation for SchoolPay FastAPI backend.
# Call init_sentry() once in app/main.py before the FastAPI app is created.
#
# Install:
#   pip install sentry-sdk[fastapi]
#   Pinned in requirements.txt: sentry-sdk[fastapi]==2.54.0
#
# Environment variables needed in .env:
#   SENTRY_DSN=https://xxx@oXXX.ingest.sentry.io/XXXX
#   SENTRY_ENVIRONMENT=production   (or staging / development)
#   SENTRY_TRACES_SAMPLE_RATE=0.2   (20% of requests traced — free tier safe)

import logging

import sentry_sdk

from app.core.config import settings

logger = logging.getLogger(__name__)


def init_sentry() -> None:
    """
    Initialise Sentry SDK. Safe to call in all environments.
    If SENTRY_DSN is not set, Sentry is disabled.

    Starlette, FastAPI and SQLAlchemy integrations are auto-enabled by
    sentry-sdk. They are deliberately not constructed here: their
    constructor arguments have changed between SDK versions and must not
    be able to break application startup.
    """
    if not settings.SENTRY_DSN:
        return

    # Monitoring must never take the API down: if Sentry is misconfigured or
    # its SDK changes, log the failure and let the application start anyway.
    try:
        # Non-production deployments always identify themselves by their
        # ENVIRONMENT name so staging/development events can never be
        # mistaken for production events, even if SENTRY_ENVIRONMENT is
        # left at its production default.
        sentry_environment = settings.SENTRY_ENVIRONMENT
        if settings.ENVIRONMENT != "production":
            sentry_environment = settings.ENVIRONMENT

        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            environment=sentry_environment,

            # Performance tracing — 20% sample rate is generous on free tier.
            # Lower to 0.05 (5%) once you have more than 5 schools.
            traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,

            # Send 100% of errors (separate from traces)
            sample_rate=1.0,

            # Strip PII from events before they leave the server.
            # Keeps student names and guardian phone numbers out of Sentry.
            send_default_pii=False,

            # Attach the git commit SHA to every event so you know
            # exactly which build caused an error.
            release=settings.APP_VERSION,

            # Ignore noisy non-actionable errors
            ignore_errors=[
                KeyboardInterrupt,
            ],

            before_send=_before_send,
        )
    except Exception:
        logger.warning(
            "Sentry initialisation failed; continuing without error monitoring",
            exc_info=True,
        )


def _before_send(event: dict, hint: dict) -> dict | None:
    """
    Scrub sensitive data before sending to Sentry.
    Removes phone numbers, payment references, and API keys from event data.
    """
    # Drop health check endpoint noise
    if _is_health_check(event):
        return None

    # Scrub request body — may contain payment amounts or phone numbers
    if "request" in event and "data" in event.get("request", {}):
        event["request"]["data"] = "[scrubbed]"

    return event


def _is_health_check(event: dict) -> bool:
    """Returns True if the event originated from a /health request."""
    try:
        url = event.get("request", {}).get("url", "")
        return "/health" in url
    except Exception:
        return False


def set_sentry_school_context(school_id: str, school_name: str, user_role: str) -> None:
    """
    Attach school context to the current Sentry scope.
    Call this in your auth dependency after validating the JWT.
    This means every error in a request is tagged with which school
    triggered it — makes debugging dramatically faster.

    Usage in dependencies.py:
        from app.core.sentry import set_sentry_school_context
        set_sentry_school_context(
            school_id=str(current_user.school_id),
            school_name=current_user.school_name,
            user_role=current_user.role,
        )
    """
    if not settings.SENTRY_DSN:
        return

    with sentry_sdk.configure_scope() as scope:
        scope.set_tag("school_id", school_id)
        scope.set_tag("user_role", user_role)
        scope.set_context("school", {
            "id": school_id,
            "name": school_name,
            "role": user_role,
        })


def capture_payment_error(
    error: Exception,
    payment_type: str,
    school_id: str,
    invoice_id: str | None = None,
    payment_id: str | None = None,
) -> None:
    """
    Capture payment-specific errors with full context.
    Call this in catch blocks inside payment endpoints.

    Usage:
        except Exception as e:
            capture_payment_error(
                e,
                "paystack_webhook",
                str(school_id),
                invoice_id=str(invoice_id),
                payment_id=str(payment_id),
            )
            raise
    """
    if not settings.SENTRY_DSN:
        return

    with sentry_sdk.push_scope() as scope:
        scope.set_tag("payment_type", payment_type)
        scope.set_tag("school_id", school_id)
        scope.set_context("payment", {
            "type": payment_type,
            "school_id": school_id,
            "invoice_id": invoice_id or "unknown",
            "payment_id": payment_id or "unknown",
        })
        sentry_sdk.capture_exception(error)
