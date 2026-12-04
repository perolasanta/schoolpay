#!/usr/bin/env python3
"""Create or update the five staging login accounts in the staging Supabase project.

STG_PW is read only from the process environment. It is never accepted as a
command-line argument or loaded from an environment file.

Run inside the backend container, for example:
    python /seed/staging_users.py [--with-test-school]
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta, timezone
from typing import Any

# seed_staging.py owns the existing production-target guard. Both scripts are
# mounted beside each other at /seed in the staging backend container.
from seed_staging import _assert_safe_target, _load_config

SCHOOL_ACCOUNTS = (
    ("Staging Admin", "staging.admin@schoolpay.com.ng", "school_admin"),
    ("Staging Bursar", "staging.bursar@schoolpay.com.ng", "bursar"),
    ("Staging Teacher", "staging.teacher@schoolpay.com.ng", "teacher"),
)
PLATFORM_ACCOUNTS = (
    ("Staging Platform Admin", "staging.platform@schoolpay.com.ng", "platform_admin"),
    ("Staging Platform Support", "staging.support@schoolpay.com.ng", "platform_support"),
)
TEST_SCHOOL_ACCOUNT = (
    "Staging Test Admin",
    "staging.testadmin@schoolpay.com.ng",
    "school_admin",
)


def _auth_user_id(auth_admin: Any, email: str, password: str, full_name: str) -> str:
    """Create or reset a confirmed Auth user and return its UUID as a string."""
    existing = None
    page = 1
    while page <= 100:
        try:
            users = auth_admin.list_users(page=page, per_page=100)
        except TypeError:
            # Compatibility with older supabase-py releases supported by the
            # repository's lower-bound dependency declaration.
            users = auth_admin.list_users()
            page = 100
        if hasattr(users, "users"):
            users = users.users
        users = list(users or [])
        existing = next(
            (user for user in users if (getattr(user, "email", "") or "").lower() == email.lower()),
            None,
        )
        if existing or len(users) < 100:
            break
        page += 1

    attributes = {
        "email": email,
        "password": password,
        "email_confirm": True,
        "user_metadata": {"full_name": full_name},
    }
    if existing:
        response = auth_admin.update_user_by_id(str(existing.id), attributes)
        user = getattr(response, "user", None)
        return str(getattr(user, "id", None) or existing.id)

    response = auth_admin.create_user(attributes)
    user = getattr(response, "user", None)
    if user is None or not getattr(user, "id", None):
        raise RuntimeError("Auth user creation returned no user")
    return str(user.id)


def _upsert_school_user(
    client: Any,
    *,
    school_id: str,
    auth_id: str,
    full_name: str,
    email: str,
    role: str,
    timestamp: str,
) -> None:
    row = {
        "school_id": school_id,
        "auth_id": auth_id,
        "full_name": full_name,
        "email": email,
        "role": role,
        "is_active": True,
        "must_change_password": False,
        "password_changed_at": timestamp,
    }
    found = (
        client.table("users")
        .select("id")
        .eq("school_id", school_id)
        .eq("email", email)
        .limit(1)
        .execute()
    )
    if found.data:
        client.table("users").update(row).eq("id", found.data[0]["id"]).execute()
    else:
        client.table("users").insert(row).execute()


def _upsert_platform_user(
    client: Any,
    *,
    auth_id: str,
    full_name: str,
    email: str,
    role: str,
) -> None:
    row = {
        "auth_id": auth_id,
        "full_name": full_name,
        "email": email,
        "role": role,
        "is_active": True,
    }
    found = (
        client.table("platform_users")
        .select("id")
        .eq("email", email)
        .limit(1)
        .execute()
    )
    if found.data:
        client.table("platform_users").update(row).eq("id", found.data[0]["id"]).execute()
    else:
        client.table("platform_users").insert(row).execute()


def _find_demo_school(client: Any) -> dict[str, Any]:
    result = (
        client.table("schools")
        .select("id, demo_expires_at")
        .eq("subdomain", "demo")
        .eq("mode", "demo")
        .limit(1)
        .execute()
    )
    if not result.data:
        raise RuntimeError("demo school with subdomain 'demo' and mode 'demo' was not found")
    return result.data[0]


def _extend_demo_expiry(client: Any, school: dict[str, Any], now: datetime) -> None:
    # Ensure expiry is at least one year from this run, without extending it
    # again on every idempotent invocation or shortening a later expiry.
    target = now + timedelta(days=365)
    current_raw = school.get("demo_expires_at")
    current = None
    if current_raw:
        current = datetime.fromisoformat(str(current_raw).replace("Z", "+00:00"))
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
    if current is None or current < target:
        client.table("schools").update({"demo_expires_at": target.isoformat()}).eq(
            "id", school["id"]
        ).eq("subdomain", "demo").eq("mode", "demo").execute()


def _ensure_test_school(client: Any) -> dict[str, Any]:
    """Create/normalize the opt-in test school using schema-allowed mode=live."""
    full_name, email, _role = TEST_SCHOOL_ACCOUNT
    found = (
        client.table("schools")
        .select("id")
        .eq("subdomain", "staging-test")
        .limit(1)
        .execute()
    )
    row = {
        "name": "Staging Test School",
        "subdomain": "staging-test",
        "email": email,
        "subscription_status": "trial",
        "is_active": True,
        # migrations/015_school_demo_mode.sql allows only 'live' and 'demo'.
        "mode": "live",
    }
    if found.data:
        result = (
            client.table("schools")
            .update(row)
            .eq("id", found.data[0]["id"])
            .eq("subdomain", "staging-test")
            .execute()
        )
        if result.data:
            return result.data[0]
        return {"id": found.data[0]["id"]}
    result = client.table("schools").insert(row).execute()
    if not result.data:
        raise RuntimeError("test school creation returned no row")
    return result.data[0]


def _reason(exc: Exception) -> str:
    # Provider/database exception text can contain request details. Report only
    # the exception class so neither credentials nor raw provider text leak.
    return f"{type(exc).__name__} (details suppressed)"


def _print_results(results: list[tuple[str, str, str, str]]) -> None:
    headers = ("target", "email", "role", "OK/FAILED reason")
    rows = [headers, *results]
    widths = [max(len(row[index]) for row in rows) for index in range(4)]
    print(" | ".join(value.ljust(widths[index]) for index, value in enumerate(headers)))
    print("-+-".join("-" * width for width in widths))
    for row in results:
        print(" | ".join(value.ljust(widths[index]) for index, value in enumerate(row)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-test-school",
        action="store_true",
        help="also create/update a non-demo Staging Test School and its school admin",
    )
    args = parser.parse_args(argv)

    config = _load_config()
    # Reuse the established staging/production URL guard, and fail closed when
    # its production-ref denylist is not configured (an uncheckable target is unsafe).
    prod_refs = config.get("PROD_SUPABASE_REF", "").strip()
    if not prod_refs:
        raise SystemExit("REFUSING to provision: PROD_SUPABASE_REF must be configured.")
    supabase_url, service_key = _assert_safe_target(config)

    # Deliberately read only from the process environment, never from config,
    # dotenv, argv, stdin arguments, or a file.
    password = os.environ.get("STG_PW")
    if not password:
        raise SystemExit("REFUSING to provision: STG_PW must be set in the process environment.")

    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    client = create_client(
        supabase_url,
        service_key,
        options=SyncClientOptions(schema=config.get("DB_SCHEMA") or "schoolpay"),
    )
    now = datetime.now(timezone.utc)
    timestamp = now.isoformat()
    results: list[tuple[str, str, str, str]] = []

    try:
        demo_school = _find_demo_school(client)
        try:
            _extend_demo_expiry(client, demo_school, now)
            results.append(("schools (demo expiry)", "demo", "365-day minimum", "OK"))
        except Exception as exc:
            results.append(("schools (demo expiry)", "demo", "365-day minimum", f"FAILED: {_reason(exc)}"))
    except Exception as exc:
        demo_school = None
        results.append(("schools (demo expiry)", "demo", "365-day minimum", f"FAILED: {_reason(exc)}"))

    for full_name, email, role in SCHOOL_ACCOUNTS:
        target = "schoolpay.users (demo)"
        if demo_school is None:
            results.append((target, email, role, "FAILED: demo school unavailable"))
            continue
        try:
            auth_id = _auth_user_id(client.auth.admin, email, password, full_name)
            _upsert_school_user(
                client,
                school_id=str(demo_school["id"]),
                auth_id=auth_id,
                full_name=full_name,
                email=email,
                role=role,
                timestamp=timestamp,
            )
            results.append((target, email, role, "OK"))
        except Exception as exc:
            results.append((target, email, role, f"FAILED: {_reason(exc)}"))

    for full_name, email, role in PLATFORM_ACCOUNTS:
        target = "schoolpay.platform_users"
        try:
            auth_id = _auth_user_id(client.auth.admin, email, password, full_name)
            _upsert_platform_user(
                client,
                auth_id=auth_id,
                full_name=full_name,
                email=email,
                role=role,
            )
            results.append((target, email, role, "OK"))
        except Exception as exc:
            results.append((target, email, role, f"FAILED: {_reason(exc)}"))

    if args.with_test_school:
        full_name, email, role = TEST_SCHOOL_ACCOUNT
        target = "schoolpay.users (Staging Test School, mode=live)"
        try:
            school = _ensure_test_school(client)
            auth_id = _auth_user_id(client.auth.admin, email, password, full_name)
            _upsert_school_user(
                client,
                school_id=str(school["id"]),
                auth_id=auth_id,
                full_name=full_name,
                email=email,
                role=role,
                timestamp=timestamp,
            )
            results.append((target, email, role, "OK"))
        except Exception as exc:
            results.append((target, email, role, f"FAILED: {_reason(exc)}"))

    _print_results(results)
    return 1 if any(status.startswith("FAILED") for *_fields, status in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
