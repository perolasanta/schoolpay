#  === payments.py ===
# ============================================================
# app/api/v1/endpoints/payments.py
#
# Client usage is clear and deliberate:
#
#   SchoolDB       → cash payments, transfer approval, void,
#                    payment history — all school-admin/bursar ops
#
#   supabase_admin → Paystack webhook ONLY
#                    Reason: webhook has no user JWT — it comes
#                    directly from Paystack's servers. We verify
#                    HMAC signature as the credential instead.
#                    We still manually verify school ownership
#                    via the invoice record itself.
#
#   httpx          → outbound calls to Paystack API and n8n
# ============================================================

import hashlib
import hmac
import json
import logging
import re
from decimal import Decimal
from typing import Optional, List
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Query, status, BackgroundTasks
from postgrest.exceptions import APIError
from pydantic import ValidationError
from fastapi.responses import StreamingResponse


# We import generate_receipt_pdf inside the endpoint function to avoid circular imports,
# since it also imports some of the same database models.

from app.core.config import settings
from app.core.database import SchoolDB, supabase_admin, make_query_client
from app.core.security import CurrentUser, get_active_user, require_roles
from app.core.sentry import capture_payment_error
from app.schemas.payments import (
    InitializePaymentRequest, InitializePaymentResponse,
    CashPaymentRequest, BankTransferRequest,
    ApproveTransferRequest, VoidPaymentRequest,
    PaymentResponse, PendingTransferItem,
)
from app.schemas.common import APIResponse
from app.services.activity_service import log_activity
from app.utils.receipt import generate_receipt_number
from app.utils.sms import send_payment_success_notifications
from app.utils.pdf_receipt import generate_receipt_pdf
from app.utils.idempotency import (
    get_init_replay,
    remember_init_replay,
    mark_webhook_event_seen,
)
from app.services.pricing_service import build_paystack_charge
from app.services.school_mode_service import (
    resolve_paystack_credentials,
    is_demo,
    online_payments_enabled,
    ONLINE_PAYMENTS_DISABLED_DETAIL,
)

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/payments", tags=["Payments"])
public_router = APIRouter(prefix="/pay", tags=["Public Payment"])


# ═══════════════════════════════════════════════════════════
# FLOW 1: PAYSTACK ONLINE — initialize
# ═══════════════════════════════════════════════════════════

@router.post("/initialize", response_model=APIResponse[InitializePaymentResponse])
async def initialize_payment(body: InitializePaymentRequest, request: Request):
    """
    Called from the parent's browser on the public payment page.
    No JWT — the payment_token is the credential (from the SMS link).
    Uses supabase_admin because there is no user session.
    """
    school_id: str | None = None
    invoice_id: str | None = str(body.invoice_id)
    payment_id: str | None = None
    try:
        ttl_seconds = settings.IDEMPOTENCY_TTL_SECONDS

        invoice = (
            supabase_admin.table("invoices")
            .select("id, school_id, student_id, total_amount, amount_paid, status, currency")
            .eq("payment_token", str(body.payment_token))
            .limit(1)
            .execute()
        )
        if not invoice.data:
            raise HTTPException(status_code=404, detail="Invoice not found")

        inv = invoice.data[0]
        school_id = str(inv["school_id"])
        if not online_payments_enabled(school_id):
            raise HTTPException(status_code=403, detail=ONLINE_PAYMENTS_DISABLED_DETAIL)

        # Shared store-backed idempotency (works across gunicorn workers in one app instance).
        idem_key = request.headers.get("x-idempotency-key") or f"{body.invoice_id}:{body.payment_token}:{body.email.strip().lower()}"
        replay = get_init_replay(idem_key, ttl_seconds=ttl_seconds)
        if replay:
            return APIResponse(
                data=InitializePaymentResponse(
                    authorization_url=replay["authorization_url"],
                    access_code=replay["access_code"],
                    reference=replay["reference"],
                ),
                message="Idempotent replay",
            )

        if inv["status"] == "paid":
            raise HTTPException(status_code=400, detail="This invoice is already fully paid.")

        paystack_secret, _ = resolve_paystack_credentials(school_id)

        balance = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
        charge  = build_paystack_charge(float(balance))

        # Fetch the school's Paystack subaccount for split payment routing.
        # Every kobo goes to the school's account; your platform fee is
        # automatically split by Paystack based on PAYSTACK_PLATFORM_FEE_PERCENT.
        subaccount_result = (
            make_query_client().table("school_bank_accounts")
            .select("paystack_subaccount_code, is_verified")
            .eq("school_id", inv["school_id"])
            .limit(1)
            .execute()
        )
        

        subaccount_code: str | None = None
        if not is_demo(school_id):
            if subaccount_result.data and subaccount_result.data[0].get("is_verified"):
                subaccount_code = subaccount_result.data[0].get("paystack_subaccount_code")

        # Build Paystack payload — subaccount is optional (graceful if not set up yet)
        paystack_payload: dict = {
            "email":    body.email,
            "amount":   charge["paystack_kobo"],  # kobo — includes convenience fee
            "currency": inv.get("currency", "NGN"),
            "metadata": {
                "invoice_id":    str(body.invoice_id),
                "school_id":     inv["school_id"],
                "student_id":    inv["student_id"],
                "payment_token": str(body.payment_token),
            },
            "callback_url": f"{settings.PAYMENT_PAGE_URL}/pay/{body.payment_token}/callback",
        }
        if subaccount_code:
            paystack_payload["subaccount"] = subaccount_code
            # "subaccount" bearer = school pays Paystack's transaction fee.
            # Your platform fee % is automatically split to your account.
            paystack_payload["bearer"] = "subaccount"

        async with httpx.AsyncClient() as client:
            resp = await client.post(
            f"{settings.PAYSTACK_BASE_URL}/transaction/initialize",
            headers={"Authorization": f"Bearer {paystack_secret}"},
            json=paystack_payload,
        )

        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="Could not create payment. Try again.")

        data = resp.json()["data"]

        # Record a pending payment row so the webhook can find it by reference
        supabase_admin.table("payments").insert({
            "school_id":      inv["school_id"],
            "invoice_id":     str(body.invoice_id),
            "student_id":     inv["student_id"],
            "amount":         float(balance),
            "convenience_fee":    charge["convenience_fee"],   
            "total_charged":      charge["total_charged"],     
            "paystack_deduction": charge["paystack_deduction"],
            "payment_method": "paystack",
            "reference":      data["reference"],
            "status":         "pending",
            "currency":       inv.get("currency", "NGN"),
        }).execute()

        remember_init_replay(
            idem_key,
            {
                "authorization_url": data["authorization_url"],
                "access_code": data["access_code"],
                "reference": data["reference"],
            },
        )

        return APIResponse(data=InitializePaymentResponse(
            authorization_url=data["authorization_url"],
            access_code=data["access_code"],
            reference=data["reference"],
        ))
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="paystack_initialize",
            school_id=school_id or "unknown",
            invoice_id=invoice_id,
            payment_id=payment_id,
        )
        raise


# ═══════════════════════════════════════════════════════════
# FLOW 1: PAYSTACK WEBHOOK — Paystack calls this, not the user
# ═══════════════════════════════════════════════════════════

@router.post("/webhook/paystack")
async def paystack_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Paystack calls this endpoint directly — no user JWT exists.
    HMAC signature verification is the ONLY credential check.
    We use supabase_admin here because:
      1. No JWT to work with
      2. We still verify school ownership via the stored payment record
      3. The HMAC check ensures only Paystack can trigger this
    """
    school_id: str | None = None
    invoice_id: str | None = None
    payment_id: str | None = None
    try:
        body_bytes = await request.body()

        # Verify HMAC — reject immediately if wrong
        received = request.headers.get("x-paystack-signature", "")
        # Paystack signs webhooks with the account's SECRET key.
        # Accept both live + test secrets (and legacy webhook secrets, if set).
        secrets = [
            settings.PAYSTACK_SECRET_KEY,
            settings.PAYSTACK_TEST_SECRET_KEY,
            settings.PAYSTACK_WEBHOOK_SECRET,
            settings.PAYSTACK_TEST_WEBHOOK_SECRET,
        ]

        valid = False
        for secret in secrets:
            if not secret:
                continue
            expected = hmac.new(
                secret.encode(),
                body_bytes,
                hashlib.sha512,
            ).hexdigest()
            if hmac.compare_digest(expected, received):
                valid = True
                break

        if not valid:
            raise HTTPException(status_code=400, detail="Invalid signature")

        event = json.loads(body_bytes)
        if event.get("event") != "charge.success":
            return {"status": "ignored"}

        data      = event["data"]
        if data.get("status") != "success":  
            return {"status": "ignored"}
        reference = data.get("reference")
        event_id = str(data.get("id") or reference or "")
        metadata  = data.get("metadata") or {}
        invoice_id = metadata.get("invoice_id")
        payment_token = metadata.get("payment_token")
        school_id = metadata.get("school_id")


        if not reference:
            return {"status": "missing_data"}

        ttl_seconds = settings.IDEMPOTENCY_TTL_SECONDS

        # Shared store-backed replay protection across gunicorn workers.
        if event_id and mark_webhook_event_seen(event_id, ttl_seconds=ttl_seconds):
            return {"status": "duplicate_event"}

        # Find the pending payment we created during initialize
        payment = (
            supabase_admin.table("payments")
            .select("id, school_id, student_id, amount")
            .eq("reference", reference)
            .eq("status", "pending")
            .limit(1)
            .execute()
        )
        if not payment.data:
            return {"status": "already_processed"}

        pay = payment.data[0]
        payment_id = str(pay.get("id") or "") or None
        school_id = str(pay.get("school_id") or school_id or "unknown")
        receipt_number = generate_receipt_number()
        
        # Paystack returns amount in kobo — convert to naira
        actual_amount = Decimal(str(data.get("amount", 0))) / 100

        updated = supabase_admin.table("payments").update({
            "status":         "success",
            "approval_status": "approved",
            "receipt_number": receipt_number,
            # Keep original invoice portion in amount; store charged total separately
            "amount":        float(pay["amount"]),
            "total_charged": float(actual_amount),
            "payment_date":   datetime.now(timezone.utc).isoformat(),
        }).eq("id", pay["id"]).eq("status", "pending").execute()
        if not updated.data:
            return {"status": "already_processed"}
        # DB trigger auto-updates invoice status

        await log_activity(
            school_id=pay["school_id"],
            action="payment.paystack_confirmed",
            entity_type="payment", entity_id=pay["id"],
            metadata={"reference": reference, "amount": pay["amount"]},
        )
        # Do not block webhook acknowledgement on provider availability.
        background_tasks.add_task(
            send_payment_success_notifications,
            payment_id=pay["id"],
            school_id=pay["school_id"],
            student_id=pay["student_id"],
            amount=float(actual_amount),
            receipt_number=receipt_number,
            payment_method="paystack",
            payment_token=payment_token,
        )
        return {"status": "processed"}
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="paystack_webhook",
            school_id=school_id or "unknown",
            invoice_id=str(invoice_id) if invoice_id else None,
            payment_id=payment_id,
        )
        raise


# ═══════════════════════════════════════════════════════════
# FLOW 2: BANK TRANSFER
# ═══════════════════════════════════════════════════════════

# Roles allowed to confirm a transfer at the moment they record it
# (same roles that may record cash).
STAFF_CONFIRM_ROLES = {"school_admin", "bursar", "demo_viewer"}


def _requires_transfer_approval(school_id: str) -> bool:
    """Fail safe: unknown setting state means transfers require approval."""
    try:
        res = (
            supabase_admin.table("schools")
            .select("require_transfer_approval")
            .eq("id", school_id)
            .limit(1)
            .execute()
        )
        if res.data:
            return bool(res.data[0].get("require_transfer_approval"))
        return True
    except Exception:
        logger.warning("Could not read require_transfer_approval for school %s", school_id, exc_info=True)
        return True


@router.post("/transfer", response_model=APIResponse[PaymentResponse], status_code=201)
async def record_bank_transfer(
    body: BankTransferRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(get_active_user),
):
    """Record and optionally confirm a staff bank transfer."""
    try:
        school_id = str(user.school_id)
        db = SchoolDB(school_id)
        invoice = db.require_one("invoices", str(body.invoice_id), "id, student_id, payment_token")
        role = getattr(user, "role", None)
        role = getattr(role, "value", role)
        confirm_now = (
            bool(body.confirmed_in_bank)
            and role in STAFF_CONFIRM_ROLES
            and not _requires_transfer_approval(school_id)
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        receipt_number = generate_receipt_number() if confirm_now else None
        payload = {
            "invoice_id":       str(body.invoice_id),
            "student_id":       invoice["student_id"],
            "amount":           float(body.amount),
            "payment_method":   "bank_transfer",
            "reference":        body.reference,
            "narration":        body.narration,
            "payment_date":     body.payment_date.isoformat() if body.payment_date else now_iso,
            "branch":           body.branch,
            "late_fee_amount":  float(body.late_fee_amount),
            "status":           "success" if confirm_now else "pending",
            "approval_status":  "approved" if confirm_now else "pending_approval",
            "currency":         "NGN",
            "recorded_by":      str(user.user_id),
        }
        if confirm_now:
            payload.update({"receipt_number": receipt_number, "approved_by": str(user.user_id), "approved_at": now_iso})
        row = db.insert("payments", payload)

        await log_activity(
            school_id=school_id, user_id=str(user.user_id),
            action="payment.transfer_confirmed_by_staff" if confirm_now else "payment.transfer_submitted",
            entity_type="payment", entity_id=row["id"],
            metadata={"amount": float(body.amount), "reference": body.reference, "bank_confirmed": confirm_now},
        )
        if confirm_now:
            background_tasks.add_task(
                send_payment_success_notifications,
                payment_id=row["id"], school_id=school_id, student_id=invoice["student_id"],
                amount=float(body.amount), receipt_number=receipt_number,
                payment_method="bank_transfer", payment_token=invoice.get("payment_token"),
            )
            message = f"Transfer of ₦{body.amount:,.2f} recorded and confirmed. Receipt: {receipt_number}"
        else:
            message = "Transfer recorded. Awaiting approval."
        return APIResponse(data=row, message=message)
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="bank_transfer_record",
            school_id=str(user.school_id),
            invoice_id=str(body.invoice_id),
        )
        raise


@router.post("/transfer/approve", response_model=APIResponse[PaymentResponse])
async def approve_bank_transfer(
    body: ApproveTransferRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "demo_viewer")),
):
    """Bursar approves or rejects a pending bank transfer."""
    try:
        db = SchoolDB(str(user.school_id))

        # Verify the payment exists and belongs to this school
        payment = (
            db.select("payments", "*")
            .eq("id", str(body.payment_id))
            .eq("approval_status", "pending_approval")
            .limit(1)
            .execute()
        )
        if not payment.data:
            raise HTTPException(status_code=404, detail="Payment not found or already processed")

        pay = payment.data[0]

        if (
            body.action == "approved"
            and pay.get("recorded_by")
            and str(pay["recorded_by"]) == str(user.user_id)
            and not is_demo(str(user.school_id))
            and _requires_transfer_approval(str(user.school_id))
        ):
            raise HTTPException(status_code=403, detail="You recorded this transfer, so another staff member must approve it.")

        # Fetch payment_token from the invoice for the SMS receipt link
        invoice_row = (
            db.select("invoices", "payment_token")
            .eq("id", pay["invoice_id"])
            .limit(1)
            .execute()
        )
        payment_token = invoice_row.data[0]["payment_token"] if invoice_row.data else None
        now = datetime.now(timezone.utc).isoformat()

        if body.action == "approved":
            receipt_number = generate_receipt_number()
            db.update("payments", {
                "status":         "success",
                "approval_status": "approved",
                "receipt_number": receipt_number,
                "approved_by":    str(user.user_id),
                "approved_at":    now,
            }, record_id=str(body.payment_id))

            await log_activity(
                school_id=str(user.school_id), user_id=str(user.user_id),
                action="payment.transfer_approved", entity_type="payment",
                entity_id=str(body.payment_id),
                metadata={"amount": pay["amount"], "notes": body.notes},
            )
            background_tasks.add_task(
                send_payment_success_notifications,
                payment_id=str(body.payment_id),
                school_id=str(user.school_id),
                student_id=pay["student_id"],
                amount=pay["amount"],
                receipt_number=receipt_number,
                payment_method="bank_transfer",
                payment_token=payment_token,
            )
            message = "Transfer approved. SMS sent to parent."

        else:
            db.update("payments", {
                "status":         "failed",
                "approval_status": "rejected",
                "void_reason":    body.notes,
                "approved_by":    str(user.user_id),
                "approved_at":    now,
            }, record_id=str(body.payment_id))

            await log_activity(
                school_id=str(user.school_id), user_id=str(user.user_id),
                action="payment.transfer_rejected", entity_type="payment",
                entity_id=str(body.payment_id),
                metadata={"reason": body.notes},
            )
            message = "Transfer rejected."

        updated = db.select("payments", "*").eq("id", str(body.payment_id)).limit(1).execute()
        return APIResponse(data=updated.data[0], message=message)
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="bank_transfer_approve",
            school_id=str(user.school_id),
            payment_id=str(body.payment_id),
        )
        raise


@router.get("/transfer/pending", response_model=APIResponse[List[PendingTransferItem]])
async def list_pending_transfers(
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "demo_viewer")),
):
    """Bursar's approval queue."""
    db = SchoolDB(str(user.school_id))
    result = (
        db.select(
            "payments",
            "*, students(first_name, last_name, admission_number)",
        )
        .eq("payment_method", "bank_transfer")
        .eq("approval_status", "pending_approval")
        .order("payment_date", desc=False)
        .execute()
    )
    items = []
    for p in (result.data or []):
        s = p.get("students") or {}
        items.append(PendingTransferItem(
            id=p["id"],
            student_name=f"{s.get('first_name', '')} {s.get('last_name', '')}".strip(),
            admission_number=s.get("admission_number", ""),
            class_name=None,
            amount=Decimal(str(p["amount"])),
            reference=p["reference"],
            proof_url=p.get("proof_url"),
            payment_date=p["payment_date"],
            narration=p.get("narration"),
        ))
    return APIResponse(data=items)


# ═══════════════════════════════════════════════════════════
# FLOW 3: CASH
# ═══════════════════════════════════════════════════════════

@router.post("/cash", response_model=APIResponse[PaymentResponse], status_code=201)
async def record_cash_payment(
    body: CashPaymentRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "demo_viewer")),
):
    """Bursar records cash at the counter. Immediate success — no approval needed."""
    try:
        db = SchoolDB(str(user.school_id))
        invoice = db.require_one("invoices", str(body.invoice_id), "id, student_id, payment_token")
        payment_token = invoice.get("payment_token")
        receipt_number = generate_receipt_number()

        row = db.insert("payments", {
            "invoice_id":        str(body.invoice_id),
            "student_id":        invoice["student_id"],
            "amount":            float(body.amount),
            "payment_method":    "cash",
            "receipt_number":    receipt_number,
            "narration":         body.narration,
            "payment_date":      body.payment_date.isoformat() if body.payment_date else datetime.now(timezone.utc).isoformat(),
            "branch":            body.branch,
            "collection_point":  body.collection_point,
            "late_fee_amount":   float(body.late_fee_amount),
            "status":            "success",
            "approval_status":   "approved",
            "currency":          "NGN",
            "recorded_by":       str(user.user_id),
        })

        await log_activity(
            school_id=str(user.school_id), user_id=str(user.user_id),
            action="payment.cash_recorded", entity_type="payment", entity_id=row["id"],
            metadata={"amount": float(body.amount), "receipt": receipt_number},
        )
        background_tasks.add_task(
            send_payment_success_notifications,
            payment_id=row["id"],
            school_id=str(user.school_id),
            student_id=invoice["student_id"],
            amount=float(body.amount),
            receipt_number=receipt_number,
            payment_method="cash",
            payment_token=payment_token,
        )
        return APIResponse(
            data=row,
            message=f"Cash payment of ₦{body.amount:,.2f} recorded. Receipt: {receipt_number}",
        )
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="cash_payment",
            school_id=str(user.school_id),
            invoice_id=str(body.invoice_id),
        )
        raise


# ═══════════════════════════════════════════════════════════
# VOID — only school_admin, never bursar
# ═══════════════════════════════════════════════════════════

@router.post("/void", response_model=APIResponse[PaymentResponse])
async def void_payment(
    body: VoidPaymentRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """Mark a payment as voided. NEVER deletes. DB trigger recalculates invoice."""
    try:
        db = SchoolDB(str(user.school_id))

        payment = (
            db.select("payments", "id, amount")
            .eq("id", str(body.payment_id))
            .eq("is_voided", False)
            .limit(1)
            .execute()
        )
        if not payment.data:
            raise HTTPException(status_code=404, detail="Payment not found or already voided")

        db.update("payments", {
            "is_voided":    True,
            "void_reason":  body.reason,
            "voided_by":    str(user.user_id),
            "voided_at":    datetime.now(timezone.utc).isoformat(),
        }, record_id=str(body.payment_id))

        await log_activity(
            school_id=str(user.school_id), user_id=str(user.user_id),
            action="payment.voided", entity_type="payment", entity_id=str(body.payment_id),
            metadata={"reason": body.reason, "original_amount": payment.data[0]["amount"]},
        )
        updated = db.select("payments", "*").eq("id", str(body.payment_id)).limit(1).execute()
        return APIResponse(data=updated.data[0], message="Payment voided")
    except Exception as e:
        capture_payment_error(
            error=e,
            payment_type="payment_void",
            school_id=str(user.school_id),
            payment_id=str(body.payment_id),
        )
        raise


# ═══════════════════════════════════════════════════════════
# PAYMENT HISTORY
# ═══════════════════════════════════════════════════════════

@router.get("/recent")
async def recent_payments(
    user: CurrentUser = Depends(get_active_user),
    limit: int = Query(default=8, ge=1, le=50),
):
    """
    Returns the most recent payments for the dashboard activity feed.
    """
    db = SchoolDB(str(user.school_id))

    result = (
        db.select(
            "payments",
            "id, amount, payment_method, status, receipt_number, created_at, payment_date, "
            "students(first_name, last_name)"
        )
        .eq("status", "success")
        .eq("is_voided", False)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )

    payments = []
    for p in (result.data or []):
        student = p.get("students") or {}
        payments.append({
            "id":             p["id"],
            "amount":         float(p["amount"]),
            "payment_method": p["payment_method"],
            "receipt_number": p.get("receipt_number"),
            "created_at":     p["created_at"],
            "payment_date":   p.get("payment_date") or p["created_at"],
            "student_name":   f"{student.get('first_name', '')} {student.get('last_name', '')}".strip(),
        })

    return APIResponse(data=payments)


@router.get("/history/{invoice_id}", response_model=APIResponse[List[PaymentResponse]])
async def get_payment_history(
    invoice_id: str,
    user: CurrentUser = Depends(get_active_user),
):
    """All payments (including voided) for a specific invoice."""
    db = SchoolDB(str(user.school_id))
    result = (
        db.select("payments", "*, users!payments_recorded_by_fkey(full_name)")
        .eq("invoice_id", invoice_id)
        .order("payment_date", desc=True)
        .execute()
    )
    payments = []
    for p in (result.data or []):
        p["recorded_by_name"] = (p.get("users") or {}).get("full_name")
        payments.append(p)
    return APIResponse(data=payments)


@router.get("/receipt/{payment_id}/pdf")
async def download_receipt_pdf(
    payment_id: str,
    user: CurrentUser = Depends(get_active_user),
):
    """
    Staff dashboard: download a PDF receipt for any payment by ID.
    Requires JWT — school_id is verified automatically.

    The parent-facing receipt download lives at:
        GET /pay/{token}/receipt
    and requires a payment_token instead of JWT.

    This endpoint is for:
    - Re-printing a receipt at the bursar counter
    - Attaching to a school's accounting records
    - Sending a copy to a parent who lost theirs
    """
    

    db = SchoolDB(str(user.school_id))

    # Fetch payment with all related data in one query
    payment = (
        db.select(
            "payments",
            "*, "
            "invoices("
            "  total_amount, amount_paid, payment_token, "
            "  terms(id, name, session_id, academic_sessions(name)), "
            "  invoice_line_items(*)"
            "), "
            "students(first_name, last_name, admission_number), "
            "users!payments_recorded_by_fkey(full_name)"
        )
        .eq("id", payment_id)
        .eq("status", "success")
        .eq("is_voided", False)
        .limit(1)
        .execute()
    )

    if not payment.data:
        existing = (
            db.select("payments", "id, approval_status, is_voided")
            .eq("id", payment_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            p = existing.data[0]
            if p.get("is_voided"):
                raise HTTPException(status_code=409, detail="This payment was voided, so no receipt is available.")
            if p.get("approval_status") == "pending_approval":
                raise HTTPException(status_code=409, detail="A receipt will be available once this transfer is approved.")
            if p.get("approval_status") == "rejected":
                raise HTTPException(status_code=409, detail="This transfer was rejected, so no receipt is available.")
        raise HTTPException(status_code=404, detail="Payment not found.")

    pay     = payment.data[0]
    inv     = pay.get("invoices") or {}
    student = pay.get("students") or {}  # Student is now a direct child of Payment
    term    = inv.get("terms") or {}     # Term is now inside Invoice
    session = term.get("academic_sessions") or {}
    
    # Extract line items from the nested invoice
    line_items = inv.get("invoice_line_items") or []
    
    # session_id for the class lookup
    session_id = term.get("session_id")

    class_name = ""
    if session_id:
        enrollment = (
            db.select("student_enrollments", "classes(name)")
            .eq("student_id", pay["student_id"])
            .eq("session_id", session_id)
            .limit(1)
            .execute()
        )
        if enrollment.data:
            class_name = (enrollment.data[0].get("classes") or {}).get("name", "")
    
            
            
    # Fetch school details for the receipt header
    school_result = (
        supabase_admin.table("schools")
        .select("name, address, phone, logo_url")
        .eq("id", str(user.school_id))
        .limit(1)
        .execute()
    )
    school = school_result.data[0] if school_result.data else {}

    # Amount paid BEFORE this payment (for balance history)
    previous_payments = (
        db.select("payments", "amount")
        .eq("invoice_id", pay["invoice_id"])
        .eq("status", "success")
        .eq("is_voided", False)
        .lt("payment_date", pay["payment_date"])
        .execute()
    )
    paid_before = sum(
        Decimal(str(p["amount"])) for p in (previous_payments.data or [])
    )

    outstanding_after = (
        Decimal(str(inv.get("total_amount", 0))) -
        Decimal(str(inv.get("amount_paid", 0)))
    )

    buf = generate_receipt_pdf(
        receipt_number=pay.get("receipt_number") or "—",
        school_name=school.get("name", "School"),
        student_name=f"{student.get('first_name', '')} {student.get('last_name', '')}".strip(),
        student_admission=student.get("admission_number", ""),
        class_name=class_name,
        term_name=term.get("name", ""),
        session_name=session.get("name", ""),
        payment_method=pay.get("payment_method", ""),
        payment_date=pay.get("payment_date"),
        amount_paid=Decimal(str(pay["amount"])),
        total_amount=Decimal(str(inv.get("total_amount", 0))),
        amount_paid_before=paid_before,
        outstanding_after=outstanding_after,
        line_items=inv.get("invoice_line_items") or [],
        recorded_by=(pay.get("users") or {}).get("full_name", ""),
        reference=pay.get("reference", ""),
        narration=pay.get("narration", ""),
        school_address=school.get("address", ""),
        school_phone=school.get("phone", ""),
        school_logo_url=school.get("logo_url", ""),
        verify_url=f"{settings.PAYMENT_PAGE_URL}/pay/{inv.get('payment_token', '')}",
    )

    receipt_no = pay.get("receipt_number") or payment_id[:8]
    filename   = f"{receipt_no.replace('/', '-')}.pdf"

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ═══════════════════════════════════════════════════════════
# PUBLIC: Parent receipt download — uses payment_id, no JWT
# Accessed from the receipt link in SMS/WhatsApp
# ═══════════════════════════════════════════════════════════






# ═══════════════════════════════════════════════════════════
# PUBLIC: Paystack callback — frontend calls this after redirect
# Returns transaction details for the success page
# ═══════════════════════════════════════════════════════════

# Paystack generates the references stored on payment rows (see the
# initialize endpoints, which save data["reference"] from Paystack).
# Paystack references use alphanumerics plus "-", ".", "=" (and "_"
# appears in some generated forms). Anything else — quotes, spaces,
# semicolons — can never be a real reference, so reject it before it
# reaches the database instead of letting it probe the query layer.
_PAYSTACK_REFERENCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._=-]{0,99}$")


@router.get("/callback")
async def payment_callback(reference: str = Query(...)):
    """
    Called by the frontend /payment/callback page after Paystack redirect.
    Paystack appends ?reference=xxx to the callback URL.

    Returns enough data to render a proper success/failure page.
    No JWT — the Paystack reference is the credential.
    """
    if not reference:
        raise HTTPException(status_code=400, detail="Missing payment reference")
    if not _PAYSTACK_REFERENCE_RE.match(reference):
        raise HTTPException(status_code=400, detail="Invalid payment reference")

    try:
        payment = (
            supabase_admin.table("payments")
            .select(
                "id, school_id, amount, status, payment_method, receipt_number, "
                "payment_date, reference, "
                "invoices("
                "  total_amount, amount_paid, status, "
                "  students(first_name, last_name), "
                "  terms(name)"
                "), "
                "schools(name)"
            )
            .eq("reference", reference)
            .limit(1)
            .execute()
        )
    except (APIError, ValidationError) as exc:
        # PostgREST can answer a rejected query with an HTML error page,
        # which supabase-py then fails to parse as JSON (ValidationError),
        # or raise APIError directly. Either way the caller only learns
        # "not found" — no 500, no Sentry noise for probe traffic.
        logger.warning(
            "Payment callback lookup failed (%s)", type(exc).__name__
        )
        raise HTTPException(status_code=404, detail="Transaction not found")

    if not payment.data:
        raise HTTPException(status_code=404, detail="Transaction not found")

    pay = payment.data[0]
    callback_school_id = str(pay.get("school_id") or "")
    if not online_payments_enabled(callback_school_id):
        raise HTTPException(status_code=403, detail=ONLINE_PAYMENTS_DISABLED_DETAIL)

    inv     = pay.get("invoices") or {}
    student = inv.get("students") or {}
    term    = inv.get("terms") or {}
    school  = pay.get("schools") or {}

    outstanding = max(
        Decimal(str(inv.get("total_amount", 0))) -
        Decimal(str(inv.get("amount_paid", 0))),
        Decimal("0")
    )

    return APIResponse(data={
        "status":          pay["status"],           # "success" | "pending" | "failed"
        "amount":          float(pay["amount"]),
        "receipt_number":  pay.get("receipt_number"),
        "payment_method":  pay.get("payment_method"),
        "payment_date":    pay.get("payment_date"),
        "reference":       pay["reference"],
        "student_name":    f"{student.get('first_name', '')} {student.get('last_name', '')}".strip(),
        "term_name":       term.get("name", ""),
        "school_name":     school.get("name", ""),
        "invoice_status":  inv.get("status"),
        "outstanding":     float(outstanding),
        "fully_paid":      inv.get("status") == "paid",
        # Receipt download link — only available once status is success
        "receipt_url":     (
            f"{settings.PAYMENT_PAGE_URL}/pay/{pay['id']}/receipt"
            if pay["status"] == "success" else None
        ),
    })
