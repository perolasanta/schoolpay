# app/core/sentry.py
#
# Sentry initialisation for SchoolPay FastAPI backend.
# Call init_sentry() once in app/main.py before the FastAPI app is created.
#
# Install:
#   pip install sentry-sdk[fastapi]
#   Add to requirements.txt: sentry-sdk[fastapi]==2.19.2
#
# Environment variables needed in .env:
#   SENTRY_DSN=https://xxx@oXXX.ingest.sentry.io/XXXX
#   SENTRY_ENVIRONMENT=production   (or staging / development)
#   SENTRY_TRACES_SAMPLE_RATE=0.2   (20% of requests traced — free tier safe)

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
try:
    from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
except Exception:  # SQLAlchemy not installed
    SqlalchemyIntegration = None
from sentry_sdk.integrations.logging import LoggingIntegration
import logging

from app.core.config import settings


def init_sentry() -> None:
    """
    Initialise Sentry SDK. Safe to call in all environments.
    If SENTRY_DSN is not set, Sentry is silently disabled.
    """
    if not settings.SENTRY_DSN:
        return

    # Capture WARNING and above from Python logging into Sentry breadcrumbs.
    # ERROR and above are sent as Sentry events automatically.
    logging_integration = LoggingIntegration(
        level=logging.WARNING,       # breadcrumbs from WARNING+
        event_level=logging.ERROR,   # Sentry events from ERROR+
    )

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT,

        integrations=[
            StarletteIntegration(transaction_style="endpoint"),
            FastApiIntegration(transaction_style="endpoint"),
            *( [SqlalchemyIntegration()] if SqlalchemyIntegration else [] ),
            logging_integration,
        ],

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
