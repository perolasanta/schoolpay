# ============================================================
# app/api/v1/endpoints/pay_page.py
#
# PUBLIC PAYMENT PAGE — No JWT required.
#
# The payment_token from the SMS link is the ONLY credential.
# This is by design. Parents don't have accounts. They receive
# a unique link and pay. Simple, fast, high conversion.
#
# Security model:
#   - payment_token is a UUID v4 (cryptographically random, 122 bits)
#   - Tokens are NOT sequential — impossible to guess
#   - Token is ONE-TIME use (invoice paid → page shows "Paid" status)
#   - No personal data is exposed beyond what's on the invoice
#
# Endpoints:
#   GET  /pay/{token}           → Returns invoice data for the payment page
#   POST /pay/{token}/paystack  → Initialises Paystack, returns redirect URL
#   GET  /pay/{token}/status    → Polls payment status (after Paystack callback)
# ============================================================

from asyncio.log import logger
from decimal import Decimal
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr

from app.core.config import settings
from app.core.database import supabase_admin, make_query_client
from app.core.sentry import capture_payment_error
from app.services.invoice_service import get_invoice_by_token
from app.services.pricing_service import build_paystack_charge
from app.services.school_mode_service import (
    resolve_paystack_credentials,
    is_demo,
    online_payments_enabled,
    ONLINE_PAYMENTS_DISABLED_DETAIL,
)
from app.utils.sms import send_payment_success_notifications
from app.utils.pdf_receipt import generate_receipt_pdf
from app.utils.receipt import generate_receipt_number

router = APIRouter(prefix="/pay", tags=["Parent Payment Page"])


# ── GET /pay/{token} ──────────────────────────────────────────
# React payment page calls this on load to get invoice details.
# Returns everything the page needs to render.

@router.get("/{token}")
async def get_payment_page(token: str):
    """
    Returns invoice details for the public payment page.
    No authentication — the token is the credential.

    What the parent sees:
    - School name
    - Their child's name
    - Term and session
    - Fee breakdown (line items)
    - Total, amount paid, balance due
    - Payment options available
    - School bank account details (for manual transfer)

    What we NEVER return:
    - Other students' data
    - School's internal IDs (we return token-scoped data only)
    - Any admin-level information
    """
    inv = await get_invoice_by_token(token)

    # Attach bank account details for the manual transfer option.
    # Parents need account name, number, and bank name to make a transfer.
    # We use school_id from the invoice — no cross-school data possible.
    school_id = inv.get("school_id")

    # Online checkout is available only when the platform switch and this
    # school's own flag are both on. Bank transfer remains available always.
    online_enabled = online_payments_enabled(str(school_id)) if school_id else False

    # Enrich with Paystack public key (safe — this is the PUBLIC key)
    if online_enabled:
        _, paystack_public = resolve_paystack_credentials(str(school_id))
        inv["paystack_public_key"] = paystack_public
    else:
        inv["paystack_public_key"] = ""
    inv["payment_token"] = token

    # Don't show any payment form if already fully paid
    balance = Decimal(str(inv["balance"]))
    online_available = online_enabled and balance > 0 and inv["status"] != "paid"
    inv["online_payments_enabled"] = online_enabled
    inv["online_payments_available"] = online_available
    # Keep the old field name for older clients, but it now reflects the
    # actual availability of online checkout for this school.
    inv["can_pay_online"] = online_available

    inv["bank_account"] = None
    if school_id:
        # Show the school's saved account even when it is unverified: the
        # details are still the correct destination for a manual transfer.
        bank_result = (
            make_query_client().table("school_bank_accounts")
            .select("bank_name, account_number, account_name, is_verified, verification_status")
            .eq("school_id", str(school_id))
            .limit(1)
            .execute()
        )
        if bank_result.data:
            b = bank_result.data[0]
            inv["bank_account"] = {
                "bank_name":      b["bank_name"],
                "account_number": b["account_number"],   # full number — parent needs this
                "account_name":   b["account_name"],
                "is_verified":    bool(b.get("is_verified")),
                "verification_status": b.get("verification_status") or (
                    "verified" if b.get("is_verified") else "unverified"
                ),
            }

    return inv

# ── POST /pay/{token}/paystack ────────────────────────────────
# Parent clicks "Pay Online" → we call Paystack Initialize API
# → return the authorization_url → frontend redirects parent.

class InitiateOnlinePayment(BaseModel):
    email: EmailStr     # Paystack needs an email for their receipt
    amount: float | None = None


@router.post("/{token}/paystack")
async def initiate_paystack_payment(token: str, body: InitiateOnlinePayment):
    """
    Initialises a Paystack transaction for the invoice identified by token.

    Flow:
    1. Validate token → get invoice
    2. Check invoice is not already paid
    3. Call Paystack Initialize → get authorization_url
    4. Store pending payment row (so webhook can find it by reference)
    5. Return authorization_url to parent's browser
    6. Parent is redirected to Paystack checkout
    7. After payment, Paystack calls our webhook (/api/v1/payments/webhook/paystack)
    8. Webhook verifies HMAC, updates payment row, triggers n8n SMS

    IMPORTANT: Never mark the invoice paid here. ONLY the webhook does that.
    The frontend callback from Paystack is NOT trustworthy — anyone can fake it.
    """
    school_id: str | None = None
    invoice_id: str | None = None
    payment_id: str | None = None
    try:
        # Get invoice (raises 404 if token invalid)
        inv_result = (
            supabase_admin.table("invoices")
            .select(
                "id, school_id, student_id, total_amount, amount_paid, "
                "status, currency, payment_token"
            )
            .eq("payment_token", token)
            .limit(1)
            .execute()
        )
        if not inv_result.data:
            raise HTTPException(status_code=404, detail="Invoice not found")

        inv = inv_result.data[0]
        school_id = str(inv.get("school_id") or "")
        invoice_id = str(inv.get("id") or "")

        if not online_payments_enabled(school_id):
            raise HTTPException(status_code=403, detail=ONLINE_PAYMENTS_DISABLED_DETAIL)

        if inv["status"] == "paid":
            raise HTTPException(
                status_code=400,
                detail="This invoice is already fully paid. No further payment needed."
            )

        balance = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
        if balance <= 0:
            raise HTTPException(status_code=400, detail="No outstanding balance on this invoice.")

        # Fetch school subaccount for Paystack split payment
        _bank_qc = make_query_client()
        _bank_result = (
            _bank_qc.table("school_bank_accounts")
            .select("paystack_subaccount_code, is_verified")
            .eq("school_id", str(inv["school_id"]))
            .limit(1)
            .execute()
        )
        _subaccount_code = None
        if not is_demo(str(inv["school_id"])):
            if _bank_result.data and _bank_result.data[0].get("is_verified"):
                _subaccount_code = _bank_result.data[0].get("paystack_subaccount_code")

        # Compute convenience fee (gross-up) so school receives full invoice amount
        payable_amount = float(min(Decimal(str(body.amount)), balance)) if body.amount else float(balance)
        charge = build_paystack_charge(payable_amount)

        # Initialize with Paystack
        paystack_secret, _ = resolve_paystack_credentials(str(inv["school_id"]))
        payment_base_url = settings.PAYMENT_PAGE_URL.rstrip("/")
        if payment_base_url.endswith("/pay"):
            payment_base_url = payment_base_url[:-4]
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{settings.PAYSTACK_BASE_URL}/transaction/initialize",
                headers={"Authorization": f"Bearer {paystack_secret}"},
                json={
                    "email":    body.email,
                    "amount":   charge["paystack_kobo"],  # Paystack uses kobo
                    "currency": inv.get("currency", "NGN"),
                    "metadata": {
                        "invoice_id":    inv["id"],
                        "school_id":     inv["school_id"],
                        "student_id":    inv["student_id"],
                        "payment_token": token,
                        # Custom fields shown on Paystack receipt
                        "custom_fields": [
                            {
                                "display_name":  "Invoice Reference",
                                "variable_name": "invoice_id",
                                "value":         inv["id"],
                            }
                        ],
                    },
                    "callback_url": f"{payment_base_url}/pay/{token}/callback",
                    **({"subaccount": _subaccount_code, "bearer": "subaccount"} if _subaccount_code else {}),
                },
            )

        if resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Could not initiate payment. Please try again or use bank transfer."
            )

        data = resp.json()["data"]

        # Store pending row — webhook will update this to success
        inserted = supabase_admin.table("payments").insert({
            "school_id":      inv["school_id"],
            "invoice_id":     inv["id"],
            "student_id":     inv["student_id"],
            "amount":             payable_amount,            # invoice portion
            "convenience_fee":    charge["convenience_fee"],
            "total_charged":      charge["total_charged"],
            "paystack_deduction": charge["paystack_deduction"],
            "payment_method": "paystack",
            "reference":      data["reference"],
            "status":         "pending",
            "approval_status": "approved",   # Paystack auto-approves on success
            "currency":       inv.get("currency", "NGN"),
        }).execute()
        if inserted.data:
            payment_id = str(inserted.data[0].get("id") or "") or None

        return {
            "authorization_url": data["authorization_url"],
            "access_code":       data["access_code"],
            "reference":         data["reference"],
        }
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="paystack_public_initialize",
            school_id=school_id or "unknown",
            invoice_id=invoice_id or None,
            payment_id=payment_id,
        )
        raise


# ── GET /pay/{token}/status ───────────────────────────────────
# Polled by the payment page after Paystack's frontend callback.
# The webhook normally updates payment status. This endpoint can also perform
# a guarded reconciliation after a direct Paystack verification.

@router.get("/{token}/status")
async def get_payment_status(
    token: str,
    background_tasks: BackgroundTasks,
    reference: str | None = None,
):
    """
    Returns the current payment status for a token.
    The React page polls this after Paystack callback to decide
    whether to show "Payment Confirmed" or "Still Processing".

    If webhook hasn't fired yet, falls back to Paystack verify API
    and reconciles the payment directly so the parent isn't left waiting.
    """
    inv_result = (
        supabase_admin.table("invoices")
        .select("id, school_id, total_amount, amount_paid, status")
        .eq("payment_token", token)
        .limit(1)
        .execute()
    )
    if not inv_result.data:
        raise HTTPException(status_code=404, detail="Invoice not found")

    inv = inv_result.data[0]

    payment_data = None
    if reference:
        pay = (
            supabase_admin.table("payments")
            .select("id, status, receipt_number, amount, payment_date, school_id, student_id")
            .eq("reference", reference)
            .limit(1)
            .execute()
        )
        payment_data = pay.data[0] if pay.data else None

        # ── Paystack verify fallback ──────────────────────────────────
        # Webhook may not have arrived yet. If payment is still pending,
        # ask Paystack directly and reconcile immediately.
        if payment_data and payment_data["status"] == "pending":
            try:
                school_id = str(payment_data.get("school_id") or inv.get("school_id") or "")
                paystack_secret, _ = resolve_paystack_credentials(school_id) if school_id else (settings.PAYSTACK_SECRET_KEY, "")
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.get(
                        f"https://api.paystack.co/transaction/verify/{reference}",
                        headers={
                            "Authorization": f"Bearer {paystack_secret}"
                        },
                    )
                if resp.status_code == 200:
                    ps_data = resp.json().get("data", {})
                    if ps_data.get("status") == "success":
                        actual_amount = Decimal(str(ps_data.get("amount", 0))) / 100

                        # Generate receipt number same way your webhook does
                        receipt_number = generate_receipt_number()
                        

                        updated = (
                            supabase_admin.table("payments")
                            .update({
                                "status":          "success",
                                "approval_status": "approved",
                                "receipt_number":  receipt_number,
                                "total_charged":   float(actual_amount),
                                "payment_date":    datetime.now(timezone.utc).isoformat(),
                            })
                            .eq("id", payment_data["id"])
                            .eq("status", "pending")  # guard against double update
                            .execute()
                        )

                        if updated.data:
                            # Re-fetch invoice so balance reflects the update
                            inv_result = (
                                supabase_admin.table("invoices")
                                .select("id, total_amount, amount_paid, status")
                                .eq("payment_token", token)
                                .limit(1)
                                .execute()
                            )
                            inv = inv_result.data[0]
                            payment_data["status"] = "success"
                            payment_data["receipt_number"] = receipt_number
                            # The fallback won the guarded status update, so it owns
                            # dispatching the receipt notification. A later webhook
                            # will see no pending payment and safely exit.
                            background_tasks.add_task(
                                send_payment_success_notifications,
                                payment_id=payment_data["id"],
                                school_id=payment_data["school_id"],
                                student_id=payment_data["student_id"],
                                amount=float(actual_amount),
                                receipt_number=receipt_number,
                                payment_method="paystack",
                                payment_token=token,
                            )

            except Exception as exc:
                # Fallback must never break the status response
                logger.warning("Paystack verify fallback failed for ref=%s: %s", reference, exc)

    balance = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))

    return {
        "invoice_status": inv["status"],
        "total_amount":   float(inv["total_amount"]),
        "amount_paid":    float(inv["amount_paid"]),
        "outstanding":    float(max(balance, Decimal("0"))),
        "is_paid":        inv["status"] == "paid",
        "payment":        payment_data,
    }

class PublicTransferRequest(BaseModel):
    amount: float
    reference: str
    narration: str = ""
    branch: str = ""

@router.post("/{token}/transfer")
async def public_submit_transfer(token: str, body: PublicTransferRequest):
    """
    Parent submits bank transfer proof from the SMS payment link.
    No JWT — payment_token is the credential.
    Creates a pending payment for bursar to approve.
    """
    school_id: str | None = None
    invoice_id: str | None = None
    payment_id: str | None = None
    try:
        inv_result = (
            supabase_admin.table("invoices")
            .select("id, school_id, student_id, total_amount, amount_paid, status")
            .eq("payment_token", token)
            .limit(1)
            .execute()
        )
        if not inv_result.data:
            raise HTTPException(status_code=404, detail="Invoice not found")

        inv = inv_result.data[0]
        school_id = str(inv.get("school_id") or "")
        invoice_id = str(inv.get("id") or "")
        if inv["status"] == "paid":
            raise HTTPException(status_code=400, detail="This invoice is already fully paid.")

        balance = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
        if balance <= 0:
            raise HTTPException(status_code=400, detail="No outstanding balance.")

        result = supabase_admin.table("payments").insert({
            "school_id":       inv["school_id"],
            "invoice_id":      inv["id"],
            "student_id":      inv["student_id"],
            "amount":          float(body.amount),
            "payment_method":  "bank_transfer",
            "reference":       body.reference,
            "narration":       body.narration,
            "branch":          body.branch,
            "status":          "pending",
            "approval_status": "pending_approval",
            "currency":        "NGN",
        }).execute()

        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to record transfer.")

        payment_id = str(result.data[0].get("id") or "") or None
        return {"message": "Transfer submitted. The bursar will confirm within 24 hours.", "payment_id": result.data[0]["id"]}
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="public_transfer_submit",
            school_id=school_id or "unknown",
            invoice_id=invoice_id or None,
            payment_id=payment_id,
        )
        raise

# ── GET /pay/{token}/receipt and /pay/receipt/{token} ─────────
# Parent can download their PDF receipt from the payment page.
# No JWT — token is the credential.
@router.get("/receipt/{token}")
@router.get("/{token}/receipt")
async def download_receipt_by_token(token: str, payment_ref: str | None = None):
    """
    Downloads the PDF receipt for the most recent successful payment
    on this invoice. Parent gets this link on the confirmation page.

    If payment_ref is provided, returns receipt for that specific payment.
    Otherwise returns the most recent successful payment's receipt.
    """
    # Resolve invoice
    inv_result = (
        supabase_admin.table("invoices")
        .select(
            "id, school_id, student_id, total_amount, amount_paid, "
            "status, currency, term_id, "
            "students(first_name, last_name, admission_number), "
            "terms(name, session_id, academic_sessions(name)), "
            "schools(name, address, phone, logo_url), "
            "invoice_line_items(*)"
        )
        .eq("payment_token", token)
        .limit(1)
        .execute()
    )
    if not inv_result.data:
        raise HTTPException(status_code=404, detail="Invoice not found")

    inv     = inv_result.data[0]
    student = inv.get("students") or {}
    term    = inv.get("terms") or {}
    session = (term.get("academic_sessions") or {})
    session_id = term.get("session_id")

    # Fetch student's class for this session
    class_name = ""
    if session_id:
        enrollment = (
            supabase_admin.table("student_enrollments")
            .select("classes(name)")
            .eq("student_id", inv["student_id"])
            .eq("session_id", session_id)
            .limit(1)
            .execute()
        )
        if enrollment.data:
            class_name = (enrollment.data[0].get("classes") or {}).get("name", "")
    school  = inv.get("schools") or {}
    
    
    # Get the specific payment
    pay_query = (
        supabase_admin.table("payments")
        .select("*, users!payments_recorded_by_fkey(full_name)")
        .eq("invoice_id", inv["id"])
        .eq("status", "success")
        .eq("is_voided", False)
    )
    if payment_ref:
        pay_query = pay_query.eq("reference", payment_ref)
    else:
        pay_query = pay_query.order("payment_date", desc=True)

    pay_result = pay_query.limit(1).execute()
    if not pay_result.data:
        raise HTTPException(status_code=404, detail="No successful payment found for this invoice")

    pay = pay_result.data[0]
    # Calculate balance before this payment
    all_payments = (
        supabase_admin.table("payments")
        .select("amount, payment_date")
        .eq("invoice_id", inv["id"])
        .eq("status", "success")
        .eq("is_voided", False)
        .lt("payment_date", pay["payment_date"])   # payments BEFORE this one
        .execute()
    )
    paid_before = sum(
        Decimal(str(p["amount"])) for p in (all_payments.data or [])
    )

    outstanding_after = (
        Decimal(str(inv["total_amount"])) -
        Decimal(str(inv["amount_paid"]))
    )

    # Generate PDF
    buf = generate_receipt_pdf(
        receipt_number=pay.get("receipt_number") or "—",
        school_name=school.get("name", "School"),
        student_name=f"{student.get('first_name', '')} {student.get('last_name', '')}".strip(),
        student_admission=student.get("admission_number", ""),
        class_name=class_name,      # class data not on invoice; can enrich later
        term_name=term.get("name", ""),
        session_name=session.get("name", ""),
        payment_method=pay.get("payment_method", ""),
        payment_date=pay.get("payment_date"),
        amount_paid=Decimal(str(pay["amount"])),
        total_amount=Decimal(str(inv["total_amount"])),
        amount_paid_before=paid_before,
        outstanding_after=outstanding_after,
        line_items=inv.get("invoice_line_items") or [],
        recorded_by=(pay.get("users") or {}).get("full_name", ""),
        reference=pay.get("reference", ""),
        narration=pay.get("narration", ""),
        school_address=school.get("address", ""),
        school_phone=school.get("phone", ""),
        school_logo_url=school.get("logo_url", ""),
        verify_url=f"{settings.PAYMENT_PAGE_URL}/pay/{token}",
    )

    receipt_no = pay.get("receipt_number") or "receipt"
    filename   = f"{receipt_no.replace('/', '-')}.pdf"

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
