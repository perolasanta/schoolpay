# ============================================================
# app/core/config.py
#
# LEARNING NOTE: This file reads ALL configuration from
# environment variables. This is the 12-factor app approach.
# You never hardcode secrets in code — they live in .env
# locally, and in your VPS environment in production.
#
# Usage anywhere in the app:
#   from app.core.config import settings
#   print(settings.SUPABASE_URL)
# ============================================================

from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List
import os
from pathlib import Path

class Settings(BaseSettings):
    """
    All settings come from environment variables.
    Pydantic automatically reads .env file when running locally.
    In Docker / VPS, set these as real environment variables.
    """

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[3] / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",          # Ignore extra vars in .env
    )

    # ── App Identity ─────────────────────────────────────────
    APP_NAME: str = "SchoolPay"
    APP_VERSION: str = "1.0.0"

    # ── Database Schema ───────────────────────────────────────
    # SchoolPay tables live in the 'schoolpay' schema, not 'public'.
    # This keeps them isolated from your restaurant/n8n tables.
    # Migration 000 sets search_path automatically — you don't need
    # to prefix every table name in queries.
    DB_SCHEMA: str = "schoolpay"
    # Safe default: anything that is not explicitly marked as
    # staging/development is treated as production.
    ENVIRONMENT: str = "production"         # production | staging | development
    DEBUG: bool = False
    # Master switch for background schedulers. Staging turns this off so
    # it can never send reminders or reset demo data on a timer.
    SCHEDULERS_ENABLED: bool = True
    # PRIORITY-0: Keep production logs at INFO and suppress verbose HTTP wire logs by default.
    HTTP_CLIENT_DEBUG_LOGS: bool = False

    # PRIORITY-0: Brute-force protection knobs for login endpoints.
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 300
    LOGIN_RATE_LIMIT_MAX_PER_IP: int = 20
    LOGIN_RATE_LIMIT_MAX_PER_EMAIL: int = 10

    # PRIORITY-0: Idempotency cache TTL (initialize/webhook replay protection).
    IDEMPOTENCY_TTL_SECONDS: int = 600
    # Shared local store so idempotency works across multiple workers.
    IDEMPOTENCY_DB_PATH: str = "/tmp/schoolpay_idempotency.db"

    # ── API Settings ─────────────────────────────────────────
    API_PREFIX: str = "/api/v1"
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:3000",            # React dev server
        "http://localhost:5173",            # Vite dev server
        "https://app.schoolpay.com.ng",     # Production React dashboard
        "https://admin.schoolpay.com.ng",   # Super admin
        "https://pay.schoolpay.com.ng",     # Public payment page
    ]

    # ── Supabase ─────────────────────────────────────────────
    # Get these from: Supabase Dashboard → Settings → API
    SUPABASE_URL: str                       # e.g. https://xyz.supabase.co
    SUPABASE_ANON_KEY: str                  # Public key (safe for clients)
    SUPABASE_SERVICE_KEY: str               # Service key — NEVER expose to frontend
    # SUPABASE_SERVICE_KEY bypasses RLS. Only use in backend.

    # ── JWT Authentication ────────────────────────────────────
    # LEARNING NOTE: We sign our own JWTs that contain school_id and role.
    # This is separate from Supabase Auth's JWT — we issue ours after
    # verifying the Supabase token.
    JWT_SECRET_KEY: str                     # Generate: openssl rand -hex 32
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8    # 8 hours (a school workday)
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    
    # ── Paystack (dual environment) ───────────────────────────────
    # Global kill switch. When false, no school can start an online
    # Paystack checkout even if their per-school flag is enabled.
    # Bank transfer and cash recording continue to work normally.
    PAYSTACK_ENABLED: bool = True
    # Optional: bank details can still be saved as unverified when no key is configured.
    PAYSTACK_SECRET_KEY: str = ""     # sk_live_ — for live schools
    PAYSTACK_PUBLIC_KEY: str          # pk_live_ — for live schools
    PAYSTACK_TEST_SECRET_KEY: str = "" # sk_test_ — for demo schools
    PAYSTACK_TEST_PUBLIC_KEY: str = "" # pk_test_ — for demo schools
    PAYSTACK_WEBHOOK_SECRET: str            # Set in Paystack dashboard → Webhooks
    PAYSTACK_TEST_WEBHOOK_SECRET: str = ""  # Optional: test webhook secret for demo/test mode
    PAYSTACK_BASE_URL: str = "https://api.paystack.co"
    # Platform fee percentage taken from each online payment via Paystack split.
    # 1.0 = 1%. School receives (100 - this) percent of the charged amount,
    # minus Paystack's own transaction fee (which they deduct from the school
    # settlement when bearer = "subaccount").
    # Example: school charges ₦50,000. Platform fee = 1% = ₦500 → your account.
    # School receives ₦49,500 minus Paystack's fee (~1.5% + ₦100 cap).
    #PAYSTACK_PLATFORM_FEE_PERCENT: float = 1.0   # Override in .env

    # ── Demo mode ────────────────────────────────────────────────
    DEMO_SCHOOL_DEFAULT_EXPIRY_DAYS: int = 30
    SMS_ENABLED_IN_DEMO: bool = True  # protect your SMS credits
    DEMO_SCHOOL_RESET_INTERVAL_DAYS: int = 3
    DEMO_SCHOOL_RESET_HOUR: int = 3
    DEMO_SCHOOL_RESET_MINUTE: int = 0
    DEMO_AUTO_SEED_ON_STARTUP: bool = False
    


    # ── Termii (SMS + WhatsApp) ──────────────────────────────
    TERMII_API_KEY: str                     # From Termii dashboard
    TERMII_BASE_URL: str = "https://v3.api.termii.com"
    TERMII_SENDER_ID: str = "SchoolPay"    # Must be registered with Termii
    TERMII_CHANNEL: str = "generic"        # generic | dnd | whatsapp
    WHATSAPP_ENABLED: bool = False  # flip to True when ready

    # ── Meta WhatsApp Cloud settings (when using Meta instead of Termii)
    WHATSAPP_CLOUD_ACCESS_TOKEN: str = ""
    WHATSAPP_CLOUD_PHONE_NUMBER_ID: str = ""
    WHATSAPP_CLOUD_BUSINESS_ACCOUNT_ID: str = ""
    WHATSAPP_CLOUD_APP_SECRET: str = ""
    WHATSAPP_CLOUD_WEBHOOK_VERIFY_TOKEN: str = ""
    WHATSAPP_CLOUD_API_VERSION: str = "v27.0"

    # Which provider to use for WhatsApp messages. "termii" keeps current behaviour.
    # Set to "meta_cloud" to route WhatsApp messages to Meta WhatsApp Cloud API.
    WHATSAPP_PROVIDER: str = "termii"

    # Comma-separated phone numbers allowed to receive SMS/WhatsApp when
    # ENVIRONMENT != production. Empty means send to nobody.
    NOTIFY_ALLOWLIST: str = ""


    # ── n8n Automation ───────────────────────────────────────
    N8N_WEBHOOK_BASE_URL: str = "http://n8n:5678/webhook"
    # Internal Docker network URL — n8n is not exposed publicly
    N8N_PAYMENT_SUCCESS_WEBHOOK: str = "payment-success"
    N8N_FEE_REMINDER_WEBHOOK: str = "fee-reminder"

    # ── n8n Internal Communication ───────────────────────────────
    INTERNAL_SECRET_KEY: str    # Shared secret for n8n → FastAPI /internal/* endpoints
    
    # ── Platform Config ──────────────────────────────────────
    PLATFORM_FEE_PER_STUDENT: float = 1000.0    # ₦1000 per student per term
    MINIMUM_BILLABLE_STUDENTS: int = 100        # minimum billing floor
    TRIAL_PERIOD_DAYS: int = 30
    GRACE_PERIOD_DAYS: int = 14                 # after subscription due date
    # Per-module trial length (report_cards, and future keys such as
    # lesson_notes). Output stays watermarked until a platform admin
    # activates the module after payment.
    MODULE_TRIAL_DAYS: int = 30

    # ── Frontend URLs ────────────────────────────────────────
    FRONTEND_URL: str = "https://app.schoolpay.com.ng"
    PAYMENT_PAGE_URL: str = "https://pay.schoolpay.com.ng"
    # Parent payment links: {PAYMENT_PAGE_URL}/invoice/{token}

    # ── Public Assets ────────────────────────────────────────
    # Supabase Storage public URL for the bulk student import template.
    STUDENT_IMPORT_TEMPLATE_URL: str = "https://rkzvvruzdifqssmmrclp.supabase.co/storage/v1/object/public/templates/SchoolPay_Student_Import_Template.xlsx"

    # ── File Storage ─────────────────────────────────────────
    MAX_FILE_SIZE_MB: int = 5               # Max upload size (bank transfer proof)
    ALLOWED_FILE_TYPES: List[str] = ["image/jpeg", "image/png", "application/pdf"]

    # ── Timezone ─────────────────────────────────────────────
    TIMEZONE: str = "Africa/Lagos"
    OVERDUE_REMINDER_HOUR: int = 8      # ADD — 8 AM Lagos time
    OVERDUE_REMINDER_MINUTE: int = 0    # ADD
    # Scheduler lock TTL to prevent multi-worker duplicate runs (seconds)
    SCHEDULER_LOCK_TTL_SECONDS: int = 900

    # ── Sentry (Error Tracking) ─────────────────────────────────
    SENTRY_DSN: str = ""
    SENTRY_ENVIRONMENT: str = "production"
    SENTRY_TRACES_SAMPLE_RATE: float = 0.2
    APP_VERSION: str = "1.0.0"


    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_staging(self) -> bool:
        return self.ENVIRONMENT == "staging"


# Single instance — import this everywhere
settings = Settings()
