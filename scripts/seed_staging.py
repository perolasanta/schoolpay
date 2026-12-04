#!/usr/bin/env python3
"""Seed a STAGING Supabase project with obviously fake SchoolPay data.

Safety rules:
- Refuses to run unless ENVIRONMENT=staging.
- Refuses if SUPABASE_URL contains any value from PROD_SUPABASE_REF.
- In the backend container, uses the staging variables already injected by
  Compose's env_file; it does not require a local .env.staging file.
- A standalone run may opt into STAGING_ENV_FILE. Explicit file values take
  precedence over ambient environment variables.
- Creates fake schools/staff/students only. It never reads or copies
  production data.

Usage:
    docker compose -f docker-compose.staging.yml --env-file .env.staging exec backend python /seed/seed_staging.py

Optional standalone run:
    STAGING_ENV_FILE=/path/to/.env.staging python scripts/seed_staging.py
"""

from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import dotenv_values
from supabase import create_client
from supabase.lib.client_options import SyncClientOptions

FAKE_SCHOOLS = (
    {
        "name": "FAKE Staging School One",
        "subdomain": "fake-staging-school-1",
        "email": "fake-school-1@example.invalid",
        "phone": "00000000001",
        "address": "1 Fake Street, Testville",
    },
    {
        "name": "FAKE Staging School Two",
        "subdomain": "fake-staging-school-2",
        "email": "fake-school-2@example.invalid",
        "phone": "00000000002",
        "address": "2 Fake Avenue, Testville",
    },
)

FAKE_STUDENT_NAMES = (
    ("FAKE Ada", "Test"),
    ("FAKE Bola", "Example"),
    ("FAKE Chidi", "Sample"),
    ("FAKE Dami", "Dummy"),
)


def _load_config() -> dict[str, str]:
    """Use injected process env; an explicitly named file may override it."""
    env_file_value = os.environ.get("STAGING_ENV_FILE")
    env_file = Path(env_file_value) if env_file_value else None
    file_values = dotenv_values(env_file) if env_file is not None else {}

    config: dict[str, str] = {}
    for key, value in os.environ.items():
        config[key] = value
    for key, value in file_values.items():
        if value is not None:
            config[key] = value

    # Production refs are a safety denylist: combine both sources so an
    # empty value in one cannot hide a ref supplied by the other.
    combined_prod_refs = _split_values(os.environ.get("PROD_SUPABASE_REF") or "")
    combined_prod_refs += _split_values(file_values.get("PROD_SUPABASE_REF") or "")
    if combined_prod_refs:
        config["PROD_SUPABASE_REF"] = ",".join(dict.fromkeys(combined_prod_refs))

    if env_file is not None:
        if env_file.exists():
            print(f"Loaded staging environment from {env_file}")
        else:
            print(f"No env file at {env_file}; using process environment only")
    else:
        print("Using process environment (provided by the backend container)")
    return config


def _split_values(raw: str) -> list[str]:
    return [part for part in re.split(r"[,\s]+", raw or "") if part]


def _assert_safe_target(config: dict[str, str]) -> tuple[str, str]:
    environment = (config.get("ENVIRONMENT") or "").strip().lower()
    if environment != "staging":
        raise SystemExit(
            "REFUSING to seed: ENVIRONMENT must be exactly 'staging' "
            f"(got {environment or 'unset'!r})."
        )

    supabase_url = (config.get("SUPABASE_URL") or "").strip()
    service_key = (config.get("SUPABASE_SERVICE_KEY") or "").strip()
    if not supabase_url or not service_key:
        raise SystemExit(
            "REFUSING to seed: SUPABASE_URL and SUPABASE_SERVICE_KEY are required."
        )

    prod_refs = _split_values(config.get("PROD_SUPABASE_REF") or "")
    lowered_url = supabase_url.lower()
    for ref in prod_refs:
        if ref.lower() in lowered_url:
            raise SystemExit(
                "REFUSING to seed: SUPABASE_URL matches PROD_SUPABASE_REF "
                f"value {ref!r}. This looks like production."
            )

    if not prod_refs:
        print(
            "WARNING: PROD_SUPABASE_REF is not set. Set it to your production "
            "Supabase project ref so this script can refuse production targets.",
            file=sys.stderr,
        )

    return supabase_url, service_key


def _insert_one(client, table: str, payload: dict) -> dict:
    result = client.table(table).insert(payload).execute()
    if not result.data:
        raise RuntimeError(f"Insert into {table} returned no row: {payload}")
    return result.data[0]


def _seed_school(client, school_spec: dict, school_index: int) -> None:
    school = _insert_one(
        client,
        "schools",
        {
            "name": school_spec["name"],
            "subdomain": school_spec["subdomain"],
            "email": school_spec["email"],
            "phone": school_spec["phone"],
            "address": school_spec["address"],
            "subscription_status": "trial",
            "is_active": True,
        },
    )
    school_id = school["id"]

    session = _insert_one(
        client,
        "academic_sessions",
        {
            "school_id": school_id,
            "name": "2099/2100 FAKE SESSION",
            "start_date": "2099-09-01",
            "end_date": "2100-07-31",
            "is_active": True,
        },
    )

    term = _insert_one(
        client,
        "terms",
        {
            "school_id": school_id,
            "session_id": session["id"],
            "name": "First Term (FAKE)",
            "start_date": "2099-09-01",
            "end_date": "2099-12-15",
            "is_active": True,
        },
    )

    classes = []
    for class_number in (1, 2):
        classes.append(
            _insert_one(
                client,
                "classes",
                {
                    "school_id": school_id,
                    "name": f"FAKE Primary {class_number}",
                    "level": "primary",
                    "capacity": 40,
                    "is_active": True,
                },
            )
        )

    staff_rows = (
        ("FAKE Admin", "school_admin"),
        ("FAKE Teacher", "teacher"),
    )
    for staff_index, (name, role) in enumerate(staff_rows, start=1):
        _insert_one(
            client,
            "users",
            {
                "school_id": school_id,
                "full_name": f"{name} {school_index}",
                "email": f"fake-{role}-{school_index}@example.invalid",
                "phone": f"000000000{school_index}{staff_index}",
                "role": role,
                "is_active": True,
            },
        )

    for student_index, (first_name, last_name) in enumerate(FAKE_STUDENT_NAMES):
        student = _insert_one(
            client,
            "students",
            {
                "school_id": school_id,
                "admission_number": f"FAKE-{school_index}-{student_index + 1:03d}",
                "first_name": first_name,
                "last_name": last_name,
                "gender": "female" if student_index % 2 == 0 else "male",
                "guardian_name": f"FAKE Parent {student_index + 1}",
                "guardian_phone": f"00000000{school_index}{student_index + 1:02d}",
                "guardian_email": f"fake-parent-{school_index}-{student_index + 1}@example.invalid",
                "status": "active",
            },
        )

        class_row = classes[student_index % len(classes)]
        _insert_one(
            client,
            "student_enrollments",
            {
                "school_id": school_id,
                "student_id": student["id"],
                "session_id": session["id"],
                "class_id": class_row["id"],
                "is_active": True,
                "arm": "A",
            },
        )

        fee_structure = _insert_one(
            client,
            "fee_structures",
            {
                "school_id": school_id,
                "class_id": class_row["id"],
                "term_id": term["id"],
                "name": f"FAKE Fees - {class_row['name']}",
                "due_date": "2099-10-15",
                "is_active": True,
            },
        )

        line_items = (
            ("FAKE Tuition", "tuition", 50000),
            ("FAKE PTA Levy", "pta", 5000),
        )
        for sort_order, (name, category, amount) in enumerate(line_items):
            _insert_one(
                client,
                "fee_line_items",
                {
                    "fee_structure_id": fee_structure["id"],
                    "school_id": school_id,
                    "name": name,
                    "category": category,
                    "amount": amount,
                    "is_mandatory": True,
                    "is_one_time": False,
                    "sort_order": sort_order,
                },
            )

        total_amount = sum(item[2] for item in line_items)
        if student_index == 1:
            amount_paid, invoice_status = 20000, "partial"
        elif student_index == 2:
            amount_paid, invoice_status = total_amount, "paid"
        else:
            amount_paid, invoice_status = 0, "unpaid"

        invoice = _insert_one(
            client,
            "invoices",
            {
                "school_id": school_id,
                "student_id": student["id"],
                "term_id": term["id"],
                "fee_structure_id": fee_structure["id"],
                "subtotal": total_amount,
                "discount_amount": 0,
                "arrears_amount": 0,
                "total_amount": total_amount,
                "amount_paid": amount_paid,
                "status": invoice_status,
                "due_date": "2099-10-15",
            },
        )

        for name, category, amount in line_items:
            _insert_one(
                client,
                "invoice_line_items",
                {
                    "invoice_id": invoice["id"],
                    "school_id": school_id,
                    "name": name,
                    "category": category,
                    "amount": amount,
                    "is_mandatory": True,
                },
            )

        if amount_paid > 0:
            _insert_one(
                client,
                "payments",
                {
                    "school_id": school_id,
                    "invoice_id": invoice["id"],
                    "student_id": student["id"],
                    "amount": amount_paid,
                    "payment_method": "cash",
                    "reference": f"FAKE-REF-{school_index}-{student_index + 1}",
                    "receipt_number": f"FAKE-RCP-{school_index}-{student_index + 1:04d}",
                    "status": "success",
                    "narration": "FAKE staging payment",
                    "payment_date": datetime.now(timezone.utc).isoformat(),
                },
            )

    print(
        f"Seeded {school_spec['name']} ({school_id}): "
        "2 classes, 2 staff, 4 students, fees, invoices and payments"
    )


def main() -> int:
    config = _load_config()
    supabase_url, service_key = _assert_safe_target(config)

    client = create_client(
        supabase_url,
        service_key,
        options=SyncClientOptions(schema=config.get("DB_SCHEMA") or "schoolpay"),
    )

    subdomains = [school["subdomain"] for school in FAKE_SCHOOLS]
    existing = (
        client.table("schools")
        .select("id, subdomain")
        .in_("subdomain", subdomains)
        .execute()
    )
    if existing.data:
        print("Fake staging schools already exist; nothing to do:")
        for row in existing.data:
            print(f"  - {row['subdomain']} ({row['id']})")
        return 0

    for index, school_spec in enumerate(FAKE_SCHOOLS, start=1):
        _seed_school(client, school_spec, index)

    print("Staging seed complete. All names, phone numbers and payments are fake.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())