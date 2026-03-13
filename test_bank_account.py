#!/usr/bin/env python3
"""
SchoolPay — Bank Account & Subaccount Integration Test
Run from anywhere:
    python3 test_bank_account.py
"""

import json
import sys
import httpx

# ── CONFIG — edit these ───────────────────────────────────────
API_BASE          = "http://localhost:8000/api/v1"
PAYSTACK_BASE     = "https://api.paystack.co"
PAYSTACK_SK       = "sk_test_7cbd72985a5627f855374e818ea06b6f604a31b6"
LOGIN_EMAIL       = "admin@goldeneagles.com"
LOGIN_PASSWORD    = "admin@1234"
PAYMENT_TOKEN     = "b1f657dc-7b5b-48b2-bd2e-119c59364d6d"
PARENT_EMAIL      = "test@parent.com"
SUPABASE_URL      = "https://rkzvvruzdifqssmmrclp.supabase.co"
SUPABASE_SK       = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InJrenZ2cnV6ZGlmcXNzbW1yY2xwIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc3MDg1MDA1MiwiZXhwIjoyMDg2NDI2MDUyfQ.Ct4Ruze0yAhWehDHYO3yZgfO59QGkoag7CFUViTciJ8"
# ─────────────────────────────────────────────────────────────

PASS = "✅"
FAIL = "❌"
INFO = "ℹ️ "

def section(title):
    print(f"\n{'─'*55}")
    print(f"  {title}")
    print(f"{'─'*55}")

def check(label, condition, detail=""):
    icon = PASS if condition else FAIL
    print(f"  {icon}  {label}")
    if detail:
        print(f"       {detail}")
    return condition

def main():
    all_passed = True

    with httpx.Client(timeout=15.0) as client:

        # ── 1. DB: verify row exists in correct schema ────────
        section("1. Database — school_bank_accounts row")

        resp = client.get(
            f"{SUPABASE_URL}/rest/v1/school_bank_accounts",
            params={"select": "school_id,paystack_subaccount_code,is_verified", "limit": "5"},
            headers={
                "apikey": SUPABASE_SK,
                "Authorization": f"Bearer {SUPABASE_SK}",
                "Accept-Profile": "schoolpay",
            },
        )
        rows = resp.json() if resp.status_code == 200 else []
        has_row = isinstance(rows, list) and len(rows) > 0

        all_passed &= check("Row exists in schoolpay.school_bank_accounts", has_row,
                            f"Found {len(rows)} row(s)" if has_row else f"HTTP {resp.status_code}: {resp.text[:200]}")

        if has_row:
            row = rows[0]
            all_passed &= check("is_verified = true", row.get("is_verified") is True,
                                f"is_verified = {row.get('is_verified')}")
            all_passed &= check("paystack_subaccount_code is set",
                                bool(row.get("paystack_subaccount_code")),
                                f"code = {row.get('paystack_subaccount_code')}")
            subaccount_code = row.get("paystack_subaccount_code")
        else:
            subaccount_code = None
            print(f"  {INFO} Skipping remaining DB checks — no row found")

        # ── 2. Login ──────────────────────────────────────────
        section("2. Auth — login")

        resp = client.post(
            f"{API_BASE}/auth/login",
            json={"email": LOGIN_EMAIL, "password": LOGIN_PASSWORD},
        )
        login_ok = resp.status_code == 200 and "access_token" in resp.json().get("data", {})
        all_passed &= check("Login successful", login_ok,
                            f"HTTP {resp.status_code}" if not login_ok else "")
        token = resp.json()["data"]["access_token"] if login_ok else None

        # ── 3. GET bank account via API ───────────────────────
        section("3. API — GET /schools/bank-account")

        if token:
            resp = client.get(
                f"{API_BASE}/schools/bank-account",
                headers={"Authorization": f"Bearer {token}"},
            )
            ba_ok = resp.status_code == 200
            all_passed &= check("Endpoint returns 200", ba_ok, f"HTTP {resp.status_code}")
            if ba_ok:
                data = resp.json().get("data", {})
                all_passed &= check("subaccount_code in response",
                                    bool(data.get("paystack_subaccount_code")),
                                    f"code = {data.get('paystack_subaccount_code')}")
                all_passed &= check("is_verified = true",
                                    data.get("is_verified") is True)
                all_passed &= check("account_number masked",
                                    "****" in data.get("account_number_masked", ""),
                                    f"masked = {data.get('account_number_masked')}")

        # ── 4. Payment page includes bank details ─────────────
        section("4. Parent payment page — bank_account field")

        resp = client.get(f"{API_BASE}/pay/{PAYMENT_TOKEN}")
        page_ok = resp.status_code == 200
        all_passed &= check("GET /pay/{token} returns 200", page_ok,
                            f"HTTP {resp.status_code}")
        if page_ok:
            page_data = resp.json()
            bank = page_data.get("bank_account")
            all_passed &= check("bank_account field present", bank is not None,
                                "bank_account is null — patch not applied to pay_page.py" if bank is None else "")
            if bank:
                all_passed &= check("bank_name present", bool(bank.get("bank_name")),
                                    f"bank_name = {bank.get('bank_name')}")
                all_passed &= check("account_number present (full, for parent)",
                                    bool(bank.get("account_number")),
                                    f"account_number = {bank.get('account_number')}")
                all_passed &= check("account_name present", bool(bank.get("account_name")),
                                    f"account_name = {bank.get('account_name')}")

        # ── 5. Initialize payment — subaccount wired ──────────
        section("5. Paystack initialize — subaccount in payload")

        resp = client.post(
            f"{API_BASE}/pay/{PAYMENT_TOKEN}/paystack",
            json={"email": PARENT_EMAIL},
        )
        init_ok = resp.status_code == 200
        all_passed &= check("Initialize returns 200", init_ok,
                            f"HTTP {resp.status_code}: {resp.text[:200]}" if not init_ok else "")

        reference = None
        if init_ok:
            reference = resp.json().get("reference")
            all_passed &= check("Reference returned", bool(reference),
                                f"reference = {reference}")

        # ── 6. Verify with Paystack — confirm subaccount set ──
        section("6. Paystack verify — subaccount attached to transaction")

        if reference:
            resp = client.get(
                f"{PAYSTACK_BASE}/transaction/verify/{reference}",
                headers={"Authorization": f"Bearer {PAYSTACK_SK}"},
            )
            verify_ok = resp.status_code == 200
            all_passed &= check("Paystack verify returns 200", verify_ok)

            if verify_ok:
                tx = resp.json().get("data", {})
                tx_subaccount = tx.get("subaccount", {}).get("subaccount_code")
                subaccount_matched = (
                    bool(tx_subaccount) and
                    tx_subaccount == subaccount_code
                )
                all_passed &= check(
                    "Subaccount code attached to transaction",
                    subaccount_matched,
                    f"got '{tx_subaccount}', expected '{subaccount_code}'" if not subaccount_matched
                    else f"code = {tx_subaccount}"
                )
                print(f"\n  {INFO} Transaction status: {tx.get('status')}")
                print(f"  {INFO} Amount: ₦{tx.get('amount', 0) / 100:,.2f}")
                print(f"  {INFO} Checkout URL: https://checkout.paystack.com/{resp.json().get('data', {}).get('access_code', '')}")
        else:
            print(f"  {INFO} Skipping — no reference from step 5")

    # ── Summary ───────────────────────────────────────────────
    section("SUMMARY")
    if all_passed:
        print(f"  {PASS}  All checks passed. Subaccount split is working correctly.")
    else:
        print(f"  {FAIL}  Some checks failed. See details above.")
    print()


if __name__ == "__main__":
    main()