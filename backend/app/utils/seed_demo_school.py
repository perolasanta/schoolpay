# scripts/seed_demo_school.py
#
# Run once: python backend/app/utils/seed_demo_school.py
# Requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in environment.
#
# Creates a demo school (if missing), a demo user (if missing),
# and seeds realistic demo data. Safe to run repeatedly; it will
# skip seeding unless DEMO_FORCE_SEED=1 is set.

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from supabase import create_client
from supabase.lib.client_options import SyncClientOptions
from pathlib import Path
from dotenv import load_dotenv

try:
    from app.core.config import settings
    SCHEMA = settings.DB_SCHEMA
except Exception:
    SCHEMA = os.environ.get("DB_SCHEMA", "bursara")

# Load .env automatically for local runs
load_dotenv(Path(__file__).resolve().parents[3] / ".env")


def _resolve_client(client=None):
    if client is not None:
        return client
    try:
        from app.core.database import supabase_admin
        return supabase_admin
    except Exception:
        url = os.environ["SUPABASE_URL"]
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_KEY")
        if not key:
            raise KeyError("SUPABASE_SERVICE_ROLE_KEY missing")
        return create_client(url, key, options=SyncClientOptions(schema=SCHEMA))


def _make_client_for_schema(schema: str):
    try:
        from app.core.config import settings as app_settings
        url = app_settings.SUPABASE_URL
        key = app_settings.SUPABASE_SERVICE_KEY
    except Exception:
        url = os.environ["SUPABASE_URL"]
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_KEY")
    if not key:
        raise KeyError("SUPABASE_SERVICE_ROLE_KEY missing")
    
    # Pass schema directly into SyncClientOptions — this is the reliable way
    return create_client(
        url,
        key,
        options=SyncClientOptions(schema=schema)  # ← schema set at construction time
    )

def _set_schema(client, schema: str) -> None:
    try:
        client.postgrest.schema(schema)
    except Exception:
        # Best effort; supabase-py versions differ
        pass


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.environ.get(name)
    return value if value is not None and value.strip() != "" else default


def _ensure_demo_school(sb) -> str:
    """
    Resolve the demo school deterministically and keep it in sync with env.
    This protects against renames when the codebase changes from schoolpay → bursara.
    """
    name = _env("DEMO_SCHOOL_NAME", "Bursara Demo School")
    subdomain = _env("DEMO_SCHOOL_SUBDOMAIN", "demo")
    email = _env("DEMO_SCHOOL_EMAIL", "demo@bursara.com.ng")
    phone = _env("DEMO_SCHOOL_PHONE")
    demo_phone = _env("DEMO_NOTIFICATION_PHONE") or phone
    explicit_id = _env("DEMO_SCHOOL_ID")

    def _update_if_needed(school_id: str):
        updates = {
            "name": name,
            "subdomain": subdomain,
            "email": email,
            "phone": phone,
            "mode": "demo",
            "demo_notification_phone": demo_phone,
        }
        sb.table("schools").update(updates).eq("id", school_id).execute()

    # 1) Explicit ID wins
    if explicit_id:
        existing = (
            sb.table("schools")
            .select("id")
            .eq("id", explicit_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            _update_if_needed(explicit_id)
            return explicit_id

    # 2) Match by subdomain or email (stable identity), then fallback to mode=demo
    existing = (
        sb.table("schools")
        .select("id")
        .or_(f"subdomain.eq.{subdomain},email.eq.{email}")
        .limit(1)
        .execute()
    )
    if existing.data:
        school_id = existing.data[0]["id"]
        _update_if_needed(school_id)
        return school_id

    existing = (
        sb.table("schools")
        .select("id")
        .eq("mode", "demo")
        .limit(1)
        .execute()
    )
    if existing.data:
        school_id = existing.data[0]["id"]
        _update_if_needed(school_id)
        return school_id

    # 3) Create if missing
    result = sb.table("schools").insert({
        "name": name,
        "subdomain": subdomain,
        "email": email,
        "phone": phone,
        "mode": "demo",
        "subscription_status": "trial",
        "demo_notification_phone": demo_phone,
        "demo_last_reset_at": datetime.now(timezone.utc).isoformat(),
    }).execute()
    return (result.data or [{}])[0].get("id")


def _ensure_demo_user(sb, school_id: str) -> None:
    email = _env("DEMO_ADMIN_EMAIL", "user.demo@bursara.com.ng")
    password = _env("DEMO_ADMIN_PASSWORD", "DemoSchool123!")
    full_name = _env("DEMO_ADMIN_NAME", "Demo Viewer")
    role = _env("DEMO_ADMIN_ROLE", "demo_viewer")

    existing = (
        sb.table("users")
        .select("id")
        .eq("school_id", school_id)
        .eq("email", email)
        .limit(1)
        .execute()
    )
    if existing.data:
        return

    auth_user_id = None
    try:
        auth_res = sb.auth.admin.create_user({
            "email": email,
            "password": password,
            "email_confirm": True,
        })
        if auth_res and getattr(auth_res, "user", None):
            auth_user_id = str(auth_res.user.id)
    except Exception as exc:
        msg = str(exc).lower()
        if (
            "already registered" not in msg
            and "already been registered" not in msg
            and "email address has already been registered" not in msg
        ):
            raise

    if auth_user_id is None:
        # Fallback: find existing auth user by email
        try:
            users_page = sb.auth.admin.list_users()
            for u in users_page:
                if (u.email or "").lower() == email.lower():
                    auth_user_id = str(u.id)
                    break
        except Exception:
            pass

    if auth_user_id is None:
        raise RuntimeError("Could not resolve auth user for demo email.")

    sb.table("users").insert({
        "school_id": school_id,
        "auth_id": auth_user_id,
        "full_name": full_name,
        "email": email,
        "role": role,
        "is_active": True,
    }).execute()


def _safe_delete_table(sb, table_name: str, school_id: str) -> None:
    try:
        sb.table(table_name).delete().eq("school_id", school_id).execute()
    except Exception as exc:
        msg = str(exc).lower()
        if "relation" in msg and "does not exist" in msg:
            print(f"Skipping delete for missing table: {table_name}")
            return
        raise


def _table_exists(sb, table_name: str) -> bool:
    try:
        sb.table(table_name).select("id").limit(1).execute()
        return True
    except Exception as exc:
        msg = str(exc).lower()
        if "relation" in msg and "does not exist" in msg:
            return False
        raise


def _select_schema_client(base_client, preferred_schema: str):
    candidates = []
    for schema in [preferred_schema, "schoolpay", "bursara", "public"]:
        if schema and schema not in candidates:
            candidates.append(schema)

    # Try current client first (assumes it uses preferred_schema)
    _set_schema(base_client, preferred_schema)
    if _table_exists(base_client, "academic_sessions") and _table_exists(base_client, "terms"):
        return base_client, preferred_schema

    # Try fallbacks
    for schema in candidates:
        if schema == preferred_schema:
            continue
        try:
            test_client = _make_client_for_schema(schema)
        except Exception:
            continue
        _set_schema(test_client, schema)
        if _table_exists(test_client, "academic_sessions") and _table_exists(test_client, "terms"):
            print(f"Using schema '{schema}' for demo seed (override).")
            return test_client, schema

    return base_client, preferred_schema


def _clear_demo_school_data(sb, school_id: str) -> None:
    # Order matters for FK constraints.
    for table_name in [
        "payments",
        "invoice_line_items",
        "invoices",
        "notification_logs",
        "activity_logs",
        "student_enrollments",
        "students",
        "fee_line_items",
        "fee_structures",
        "classes",
        "terms",
        "academic_sessions",
    ]:
        _safe_delete_table(sb, table_name, school_id)


def seed_demo_school(
    school_id: Optional[str] = None,
    client=None,
    ensure_demo_user: Optional[bool] = None,
    force_seed: Optional[bool] = None,
) -> dict:
    sb = _resolve_client(client)
    sb, resolved_schema = _select_schema_client(sb, SCHEMA)
    print(f"[seed] resolved_schema={resolved_schema}, SCHEMA={SCHEMA}")

    t = sb.table

    if not school_id:
        school_id = _ensure_demo_school(sb)
        if ensure_demo_user is None:
            ensure_demo_user = True

    if ensure_demo_user:
        _ensure_demo_user(sb, school_id)
        # Auth operations can disturb the postgrest schema; rebuild data client.
        sb = _make_client_for_schema(resolved_schema)
        t = sb.table # Rebind after client switch

        

    if force_seed is None:
        force_seed = _env("DEMO_FORCE_SEED") == "1"
    existing_students = (
        t("students")
        .select("id")
        .eq("school_id", school_id)
        .limit(1)
        .execute()
    )
    if existing_students.data and not force_seed:
        print("Demo school already seeded. Skipping (set DEMO_FORCE_SEED=1 to override).")
        return {"school_id": school_id, "skipped": True}

    if not existing_students.data and not force_seed:
        # Check for partial seed artifacts (sessions/classes/etc). If present, clear and reseed.
        artifacts = (
            t("academic_sessions").select("id").eq("school_id", school_id).limit(1).execute()
        )
        artifacts = artifacts.data or []
        if artifacts:
            print("Partial demo data detected. Clearing and reseeding.")
            _clear_demo_school_data(sb, school_id)

    if force_seed:
        _clear_demo_school_data(sb, school_id)

    has_sessions = _table_exists(sb, "academic_sessions")
    has_terms = _table_exists(sb, "terms")
    if not has_sessions or not has_terms:
        missing = []
        if not has_sessions:
            missing.append("academic_sessions")
        if not has_terms:
            missing.append("terms")
        print(
            f"Skipping demo seed: missing tables in schema '{resolved_schema}': "
            f"{', '.join(missing)}"
        )
        return {"school_id": school_id, "skipped": True, "reason": "missing_tables"}

    print(f"Demo school: {school_id}")

    # ── 2. Academic session ───────────────────────────────────
    session_id = str(uuid.uuid4())
    t("academic_sessions").insert({
        "id": session_id,
        "school_id": school_id,
        "name": "2025/2026",
        "is_active": True,
        "start_date": "2025-09-01",
        "end_date": "2026-07-31",
    }).execute()

    # ── 3. Term ───────────────────────────────────────────────
    term_id = str(uuid.uuid4())
    t("terms").insert({
        "id": term_id,
        "school_id": school_id,
        "session_id": session_id,
        "name": "First Term",
        "is_active": True,
        "start_date": "2025-09-01",
        "end_date": "2025-12-15",
    }).execute()

    # ── 4. Classes + fee structures ───────────────────────────
    classes = [
        {"name": "JSS 1",     "fee": 85000},
        {"name": "JSS 2",     "fee": 87000},
        {"name": "SS 1",      "fee": 95000},
        {"name": "Primary 4", "fee": 65000},
    ]

    fee_items = {
        "JSS": [
            ("Tuition Fee",        "tuition",      60000, True),
            ("Development Levy",   "development",  15000, True),
            ("Exam Fee",           "exam",          5000, True),
            ("PTA Levy",           "pta",           5000, False),
        ],
        "SS": [
            ("Tuition Fee",        "tuition",      70000, True),
            ("Development Levy",   "development",  15000, True),
            ("Exam Fee",           "exam",          7000, True),
            ("Sport Levy",         "sport",         3000, False),
        ],
        "Primary": [
            ("Tuition Fee",        "tuition",      45000, True),
            ("Development Levy",   "development",  10000, True),
            ("Books Fee",          "books",         7000, True),
            ("PTA Levy",           "pta",           3000, False),
        ],
    }

    class_ids: dict[str, dict] = {}
    for c in classes:
        class_id = str(uuid.uuid4())
        t("classes").insert({
            "id": class_id,
            "school_id": school_id,
            "name": c["name"],
        }).execute()

        structure_id = str(uuid.uuid4())
        class_type = (
            "JSS" if "JSS" in c["name"]
            else "SS" if "SS" in c["name"]
            else "Primary"
        )
        line_items = fee_items[class_type]

        t("fee_structures").insert({
            "id": structure_id,
            "school_id": school_id,
            "class_id": class_id,
            "term_id": term_id,
            "name": f"{c['name']} First Term Fees",
            "due_date": "2025-11-30",
            "is_active": True,
        }).execute()

        sort = 1
        for name, category, amount, mandatory in line_items:
            t("fee_line_items").insert({
                "id": str(uuid.uuid4()),
                "fee_structure_id": structure_id,
                "school_id": school_id,
                "name": name,
                "category": category,
                "amount": amount,
                "is_mandatory": mandatory,
                "is_one_time": False,
                "sort_order": sort,
            }).execute()
            sort += 1

        class_ids[c["name"]] = {"id": class_id, "fee": c["fee"]}

    # ── 5. Students ───────────────────────────────────────────
    students = [
        ("Emeka", "Okafor", "JSS 1", "Mr Charles Okafor", "08056357660", "paid", 85000),
        ("Fatima", "Ibrahim", "JSS 1", "Alhaji Musa Ibrahim", "08066644210", "partial", 40000),
        ("Chukwuemeka", "Nwosu", "JSS 2", "Chief Emeka Nwosu", "08056357660", "partial", 35000),
        ("Aisha", "Salami", "JSS 2", "Mr O. Salami", "08066644210", "unpaid", 0),
        ("Oluwaseun", "Adebayo", "SS 1", "Dr Kunle Adebayo", "09027098034", "paid", 95000),
        ("Ngozi", "Eze", "SS 1", "Mrs Ada Eze", "09056357660", "partial", 55000),
        ("Taiwo", "Fashola", "Primary 4", "Mr Bola Fashola", "08066644210", "unpaid", 0),
        ("Kehinde", "Fashola", "Primary 4", "Mr Bola Fashola", "08066644210", "partial", 30000),
        ("Ifeanyi", "Obi", "JSS 1", "Mrs Chioma Obi", "09027098034", "unpaid", 0),
        ("Hauwa", "Bello", "JSS 1", "Alhaji Bello", "08056357660", "partial", 20000),
        ("Sadiq", "Lawal", "JSS 2", "Mr Lawal", "09027098034", "paid", 87000),
        ("Blessing", "Okeke", "JSS 2", "Mrs Okeke", "08066644210", "partial", 30000),
        ("Zainab", "Abubakar", "SS 1", "Dr Abubakar", "09027098034", "unpaid", 0),
        ("Segun", "Adeyemi", "SS 1", "Mr Adeyemi", "08056357660", "partial", 45000),
        ("Mary", "John", "Primary 4", "Mrs John", "09027098034", "paid", 65000),
        ("Samuel", "Peter", "Primary 4", "Mr Peter", "08056357660", "partial", 20000),
    ]

    adm_counter = 1
    for first, last, cls_name, guardian, phone, state, paid in students:
        student_id = str(uuid.uuid4())
        admission = f"DEM/2025/{adm_counter:03d}"
        fee_amount = class_ids[cls_name]["fee"]
        class_id = class_ids[cls_name]["id"]

        t("students").insert({
            "id": student_id,
            "school_id": school_id,
            "admission_number": admission,
            "first_name": first,
            "last_name": last,
            "guardian_name": guardian,
            "guardian_phone": phone,
            "status": "active",
        }).execute()

        t("student_enrollments").insert({
            "id": str(uuid.uuid4()),
            "school_id": school_id,
            "student_id": student_id,
            "session_id": session_id,
            "class_id": class_id,
            "is_active": True,
        }).execute()

        invoice_id = str(uuid.uuid4())
        token = str(uuid.uuid4())
        if paid == 0:
            inv_status = "unpaid"
        elif paid < fee_amount:
            inv_status = "partial"
        else:
            inv_status = "paid"

        t("invoices").insert({
            "id": invoice_id,
            "school_id": school_id,
            "student_id": student_id,
            "term_id": term_id,
            "subtotal": fee_amount,
            "total_amount": fee_amount,
            "amount_paid": paid,
            "status": inv_status,
            "payment_token": token,
            "due_date": "2025-11-30",
        }).execute()

        if paid > 0:
            t("payments").insert({
                "id": str(uuid.uuid4()),
                "school_id": school_id,
                "student_id": student_id,
                "invoice_id": invoice_id,
                "amount": paid,
                "payment_method": "cash",
                "status": "success",
                "is_voided": False,
                "payment_date": datetime.now(timezone.utc).isoformat(),
                "narration": "Demo seed payment",
            }).execute()

        adm_counter += 1

    print("✅ Demo school seeded successfully")
    sb.table("schools").update({
        "demo_last_reset_at": datetime.now(timezone.utc).isoformat(),
        "demo_expires_at": None,
    }).eq("id", school_id).execute()
    return {
        "school_id": school_id,
        "students": adm_counter - 1,
        "classes": len(classes),
    }


def reset_demo_school_to_seed(
    *,
    client=None,
    ensure_demo_user: Optional[bool] = True,
) -> dict:
    """
    Single, deterministic entrypoint:
    - Resolve demo school
    - Clear all demo data
    - Reseed demo data
    Safe for manual reset or scheduler usage.
    """
    sb = _resolve_client(client)
    sb, resolved_schema = _select_schema_client(sb, SCHEMA)
    school_id = _ensure_demo_school(sb)

    if ensure_demo_user:
        _ensure_demo_user(sb, school_id)
        sb = _make_client_for_schema(resolved_schema)
        

    _clear_demo_school_data(sb, school_id)
    return seed_demo_school(
        school_id=school_id,
        client=sb,
        ensure_demo_user=False,
        force_seed=True,
    )


if __name__ == "__main__":
    seed_demo_school()
