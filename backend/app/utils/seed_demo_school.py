# app/utils/seed_demo_school.py
#
# Demo seeding is handled entirely by the Supabase stored procedure
# schoolpay.seed_demo_school(). This file is a thin Python wrapper
# that calls it via RPC — no schema negotiation, no client tricks.
#
# To run manually:
#   python backend/app/utils/seed_demo_school.py

from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

logger = logging.getLogger(__name__)


def _get_client(client=None):
    if client is not None:
        return client
    try:
        from app.core.database import supabase_admin
        return supabase_admin
    except Exception:
        from supabase import create_client
        from supabase.lib.client_options import SyncClientOptions
        url = os.environ["SUPABASE_URL"]
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_KEY")
        if not key:
            raise KeyError("SUPABASE_SERVICE_ROLE_KEY missing")
        schema = os.environ.get("DB_SCHEMA", "schoolpay")
        return create_client(url, key, options=SyncClientOptions(schema=schema))


def _ensure_demo_user(client) -> None:
    """
    Create the demo viewer auth user + school user row if missing.
    This is the only thing that must stay in Python (auth admin API).
    """
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    try:
        from app.core.config import settings
        url = settings.SUPABASE_URL
        key = settings.SUPABASE_SERVICE_KEY
        schema = settings.DB_SCHEMA
    except Exception:
        url = os.environ["SUPABASE_URL"]
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_KEY")
        schema = os.environ.get("DB_SCHEMA", "schoolpay")

    email    = os.environ.get("DEMO_ADMIN_EMAIL",    "user.demo@schoolpay.com.ng")
    password = os.environ.get("DEMO_ADMIN_PASSWORD", "DemoSchool123!")
    name     = os.environ.get("DEMO_ADMIN_NAME",     "Demo Viewer")
    role     = os.environ.get("DEMO_ADMIN_ROLE",     "demo_viewer")

    # Fetch demo school id from DB
    result = client.table("schools").select("id").eq("mode", "demo").limit(1).execute()
    if not result.data:
        logger.warning("No demo school found — run seed first, then ensure_demo_user.")
        return
    school_id = result.data[0]["id"]

    # Check if user row already exists
    existing = (
        client.table("users")
        .select("id")
        .eq("school_id", school_id)
        .eq("email", email)
        .limit(1)
        .execute()
    )
    if existing.data:
        return

    # Use a separate client for auth admin calls
    auth_client = create_client(url, key, options=SyncClientOptions(schema=schema))
    auth_user_id = None

    # Check if auth user already exists
    try:
        for u in auth_client.auth.admin.list_users():
            if (u.email or "").lower() == email.lower():
                auth_user_id = str(u.id)
                break
    except Exception:
        pass

    if auth_user_id is None:
        try:
            res = auth_client.auth.admin.create_user({
                "email": email,
                "password": password,
                "email_confirm": True,
            })
            if res and getattr(res, "user", None):
                auth_user_id = str(res.user.id)
        except Exception as exc:
            logger.error("Failed to create demo auth user: %s", exc)
            raise

    if auth_user_id is None:
        raise RuntimeError("Could not resolve demo auth user.")

    client.table("users").insert({
        "school_id": school_id,
        "auth_id":   auth_user_id,
        "full_name": name,
        "email":     email,
        "role":      role,
        "is_active": True,
    }).execute()
    logger.info("Demo user created: %s", email)


def seed_demo_school(
    school_id: Optional[str] = None,
    client=None,
    ensure_demo_user: Optional[bool] = True,
    force_seed: Optional[bool] = None,
) -> dict:
    """
    Delegates all seeding to the Supabase stored procedure
    schoolpay.seed_demo_school(). Schema is handled by Postgres — not Python.
    """
    sb = _get_client(client)

    # Call the stored procedure — runs entirely in schoolpay schema
    result = sb.rpc("seed_demo_school", {}).execute()

    if not result.data:
        raise RuntimeError("seed_demo_school() RPC returned no data. Check the SQL function exists.")

    data = result.data
    logger.info("Demo school seeded via RPC: %s", data)

    # Create demo auth user after seeding (school row now exists)
    if ensure_demo_user:
        try:
            _ensure_demo_user(sb)
        except Exception as exc:
            logger.warning("Demo user setup failed (non-fatal): %s", exc)

    return data if isinstance(data, dict) else {"result": data}


def reset_demo_school_to_seed(
    *,
    client=None,
    ensure_demo_user: Optional[bool] = True,
) -> dict:
    """Alias — same as seed_demo_school, always force reseeds."""
    return seed_demo_school(
        client=client,
        ensure_demo_user=ensure_demo_user,
        force_seed=True,
    )


if __name__ == "__main__":
    import json
    result = seed_demo_school()
    print(json.dumps(result, indent=2, default=str))