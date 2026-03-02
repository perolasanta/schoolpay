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
import asyncio
from decimal import Decimal
from typing import Optional, List
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Query, status, BackgroundTasks
from fastapi.responses import StreamingResponse

# We import generate_receipt_pdf inside the endpoint function to avoid circular imports,
# since it also imports some of the same database models.

from app.core.config import settings
from app.core.database import SchoolDB, supabase_admin
from app.core.security import CurrentUser, get_active_user, require_roles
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
    ttl_seconds = settings.IDEMPOTENCY_TTL_SECONDS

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

    invoice = (
        supabase_admin.table("invoices")
        .select("id, school_id, student_id, total_amount, amount_paid, status, currency")
        .eq("payment_token", str(body.payment_token))
        .maybe_single()
        .execute()
    )
    if not invoice.data:
        raise HTTPException(status_code=404, detail="Invoice not found")

    inv = invoice.data
    if inv["status"] == "paid":
        raise HTTPException(status_code=400, detail="This invoice is already fully paid.")

    balance = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{settings.PAYSTACK_BASE_URL}/transaction/initialize",
            headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"},
            json={
                "email":    body.email,
                "amount":   int(balance * 100),       # kobo
                "currency": inv.get("currency", "NGN"),
                "metadata": {
                    "invoice_id":    str(body.invoice_id),
                    "school_id":     inv["school_id"],
                    "student_id":    inv["student_id"],
                    "payment_token": str(body.payment_token),
                },
                "callback_url": f"{settings.FRONTEND_URL}/payment/callback",
            },
        )

    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Could not create payment. Try again.")

    data = resp.json()["data"]

    # Record a pending payment row so the webhook can find it by reference
    supabase_admin.table("invoices").select("school_id").eq("id", str(body.invoice_id)).execute()
    supabase_admin.table("payments").insert({
        "school_id":      inv["school_id"],
        "invoice_id":     str(body.invoice_id),
        "student_id":     inv["student_id"],
        "amount":         float(balance),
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


# ═══════════════════════════════════════════════════════════
# FLOW 1: PAYSTACK WEBHOOK — Paystack calls this, not the user
# ═══════════════════════════════════════════════════════════

@router.post("/webhook/paystack")
async def paystack_webhook(request: Request):
    """
    Paystack calls this endpoint directly — no user JWT exists.
    HMAC signature verification is the ONLY credential check.
    We use supabase_admin here because:
      1. No JWT to work with
      2. We still verify school ownership via the stored payment record
      3. The HMAC check ensures only Paystack can trigger this
    """
    body_bytes = await request.body()

    # Verify HMAC — reject immediately if wrong
    expected = hmac.new(
        settings.PAYSTACK_WEBHOOK_SECRET.encode(),
        body_bytes,
        hashlib.sha512,
    ).hexdigest()
    received = request.headers.get("x-paystack-signature", "")

    if not hmac.compare_digest(expected, received):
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

    if not reference or not invoice_id:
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
        .maybe_single()
        .execute()
    )
    if not payment.data:
        return {"status": "already_processed"}

    pay = payment.data
    receipt_number = generate_receipt_number()

    updated = supabase_admin.table("payments").update({
        "status":         "success",
        "approval_status": "approved",
        "receipt_number": receipt_number,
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
    asyncio.create_task(
        send_payment_success_notifications(
            payment_id=pay["id"],
            school_id=pay["school_id"],
            student_id=pay["student_id"],
            amount=pay["amount"],
            receipt_number=receipt_number,
            payment_method="paystack",
        )
    )
    return {"status": "processed"}


# ═══════════════════════════════════════════════════════════
# FLOW 2: BANK TRANSFER
# ═══════════════════════════════════════════════════════════

@router.post("/transfer", response_model=APIResponse[PaymentResponse], status_code=201)
async def record_bank_transfer(
    body: BankTransferRequest,
    user: CurrentUser = Depends(get_active_user),
):
    """Record a bank transfer — stays pending until bursar approves."""
    db = SchoolDB(str(user.school_id))
    invoice = db.require_one("invoices", str(body.invoice_id), "id, student_id")

    row = db.insert("payments", {
        "invoice_id":       str(body.invoice_id),
        "student_id":       invoice["student_id"],
        "amount":           float(body.amount),
        "payment_method":   "bank_transfer",
        "reference":        body.reference,
        "narration":        body.narration,
        "payment_date":     body.payment_date.isoformat() if body.payment_date else datetime.now(timezone.utc).isoformat(),
        "branch":           body.branch,
        "late_fee_amount":  float(body.late_fee_amount),
        "status":           "pending",
        "approval_status":  "pending_approval",
        "currency":         "NGN",
        "recorded_by":      str(user.user_id),
    })

    await log_activity(
        school_id=str(user.school_id), user_id=str(user.user_id),
        action="payment.transfer_submitted", entity_type="payment", entity_id=row["id"],
        metadata={"amount": float(body.amount), "reference": body.reference},
    )
    return APIResponse(data=row, message="Transfer recorded. Awaiting bursar approval.")


@router.post("/transfer/approve", response_model=APIResponse[PaymentResponse])
async def approve_bank_transfer(
    body: ApproveTransferRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar")),
):
    """Bursar approves or rejects a pending bank transfer."""
    db = SchoolDB(str(user.school_id))

    # Verify the payment exists and belongs to this school
    payment = (
        db.select("payments", "*")
        .eq("id", str(body.payment_id))
        .eq("approval_status", "pending_approval")
        .maybe_single()
        .execute()
    )
    if not payment.data:
        raise HTTPException(status_code=404, detail="Payment not found or already processed")

    pay = payment.data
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

    updated = db.select("payments", "*").eq("id", str(body.payment_id)).maybe_single().execute()
    return APIResponse(data=updated.data, message=message)


@router.get("/transfer/pending", response_model=APIResponse[List[PendingTransferItem]])
async def list_pending_transfers(
    user: CurrentUser = Depends(require_roles("school_admin", "bursar")),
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
    user: CurrentUser = Depends(require_roles("school_admin", "bursar")),
):
    """Bursar records cash at the counter. Immediate success — no approval needed."""
    db = SchoolDB(str(user.school_id))
    invoice = db.require_one("invoices", str(body.invoice_id), "id, student_id")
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
    )
    return APIResponse(
        data=row,
        message=f"Cash payment of ₦{body.amount:,.2f} recorded. Receipt: {receipt_number}",
    )


# ═══════════════════════════════════════════════════════════
# VOID — only school_admin, never bursar
# ═══════════════════════════════════════════════════════════

@router.post("/void", response_model=APIResponse[PaymentResponse])
async def void_payment(
    body: VoidPaymentRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """Mark a payment as voided. NEVER deletes. DB trigger recalculates invoice."""
    db = SchoolDB(str(user.school_id))

    payment = (
        db.select("payments", "id, amount")
        .eq("id", str(body.payment_id))
        .eq("is_voided", False)
        .maybe_single()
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
        metadata={"reason": body.reason, "original_amount": payment.data["amount"]},
    )
    updated = db.select("payments", "*").eq("id", str(body.payment_id)).maybe_single().execute()
    return APIResponse(data=updated.data, message="Payment voided")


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
        db.select("payments", "*, users(full_name)")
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
    from fastapi.responses import StreamingResponse
    from app.utils.pdf_receipt import generate_receipt_pdf

    db = SchoolDB(str(user.school_id))

    # Fetch payment with all related data in one query
    payment = (
        db.select(
            "payments",
            "*, "
            "invoices(total_amount, amount_paid, term_id, "
            "  students(first_name, last_name, admission_number), "
            "  terms(name, academic_sessions(name)), "
            "  invoice_line_items(*)"
            "), "
            "users(full_name)"
        )
        .eq("id", payment_id)
        .eq("status", "success")
        .eq("is_voided", False)
        .maybe_single()
        .execute()
    )

    if not payment.data:
        raise HTTPException(
            status_code=404,
            detail="Payment not found, not yet confirmed, or has been voided."
        )

    pay     = payment.data
    inv     = pay.get("invoices") or {}
    student = inv.get("students") or {}
    term    = inv.get("terms") or {}
    session = (term.get("academic_sessions") or {})

    # Fetch school details for the receipt header
    school_result = (
        supabase_admin.table("schools")
        .select("name, address, phone")
        .eq("id", str(user.school_id))
        .maybe_single()
        .execute()
    )
    school = school_result.data or {}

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
        class_name="",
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

@router.get("/pay/{payment_id}/receipt")
async def download_receipt_public(payment_id: str):
    """
    Public endpoint — no JWT required.
    Parents access this from the receipt link sent via SMS/WhatsApp.
    The payment_id is not guessable (UUID), which is the security model.
    Mirrors the staff endpoint but uses supabase_admin directly.
    """
    payment = (
        supabase_admin.table("payments")
        .select(
            "*, "
            "invoices(total_amount, amount_paid, term_id, "
            "  students(first_name, last_name, admission_number), "
            "  terms(name, academic_sessions(name)), "
            "  invoice_line_items(*)"
            "), "
            "users(full_name)"
        )
        .eq("id", payment_id)
        .eq("status", "success")
        .eq("is_voided", False)
        .maybe_single()
        .execute()
    )

    if not payment.data:
        raise HTTPException(
            status_code=404,
            detail="Receipt not found. The payment may still be pending or has been voided."
        )

    pay     = payment.data
    inv     = pay.get("invoices") or {}
    student = inv.get("students") or {}
    term    = inv.get("terms") or {}
    session = (term.get("academic_sessions") or {})

    school_result = (
        supabase_admin.table("schools")
        .select("name, address, phone")
        .eq("id", pay["school_id"])
        .maybe_single()
        .execute()
    )
    school = school_result.data or {}

    previous_payments = (
        supabase_admin.table("payments")
        .select("amount")
        .eq("invoice_id", pay["invoice_id"])
        .eq("status", "success")
        .eq("is_voided", False)
        .lt("payment_date", pay["payment_date"])
        .execute()
    )
    paid_before = sum(Decimal(str(p["amount"])) for p in (previous_payments.data or []))

    outstanding_after = (
        Decimal(str(inv.get("total_amount", 0))) -
        Decimal(str(inv.get("amount_paid", 0)))
    )

    buf = generate_receipt_pdf(
        receipt_number=pay.get("receipt_number") or "—",
        school_name=school.get("name", "School"),
        student_name=f"{student.get('first_name', '')} {student.get('last_name', '')}".strip(),
        student_admission=student.get("admission_number", ""),
        class_name="",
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
    )

    receipt_no = pay.get("receipt_number") or payment_id[:8]
    filename   = f"{receipt_no.replace('/', '-')}.pdf"

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )


@public_router.get("/{payment_id}/receipt")
async def download_receipt_public(payment_id: str):
    """Public receipt download for parents — no JWT, UUID is the security."""
    payment = (
        supabase_admin.table("payments")
        .select(
            "*, "
            "invoices(total_amount, amount_paid, "
            "  students(first_name, last_name, admission_number), "
            "  terms(name, academic_sessions(name)), "
            "  invoice_line_items(*)"
            "), "
            "users(full_name)"
        )
        .eq("id", payment_id)
        .eq("status", "success")
        .eq("is_voided", False)
        .maybe_single()
        .execute()
    )

    if not payment.data:
        raise HTTPException(status_code=404, detail="Receipt not found or payment still pending.")

    pay     = payment.data
    inv     = pay.get("invoices") or {}
    student = inv.get("students") or {}
    term    = inv.get("terms") or {}
    session = (term.get("academic_sessions") or {})

    school_result = (
        supabase_admin.table("schools")
        .select("name, address, phone")
        .eq("id", pay["school_id"])
        .maybe_single()
        .execute()
    )
    school = school_result.data or {}

    previous_payments = (
        supabase_admin.table("payments")
        .select("amount")
        .eq("invoice_id", pay["invoice_id"])
        .eq("status", "success")
        .eq("is_voided", False)
        .lt("payment_date", pay["payment_date"])
        .execute()
    )
    paid_before = sum(Decimal(str(p["amount"])) for p in (previous_payments.data or []))
    outstanding_after = (
        Decimal(str(inv.get("total_amount", 0))) -
        Decimal(str(inv.get("amount_paid", 0)))
    )

    buf = generate_receipt_pdf(
        receipt_number=pay.get("receipt_number") or "—",
        school_name=school.get("name", "School"),
        student_name=f"{student.get('first_name', '')} {student.get('last_name', '')}".strip(),
        student_admission=student.get("admission_number", ""),
        class_name="",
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
    )

    receipt_no = pay.get("receipt_number") or payment_id[:8]
    filename = f"{receipt_no.replace('/', '-')}.pdf"

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )



# ═══════════════════════════════════════════════════════════
# PUBLIC: Paystack callback — frontend calls this after redirect
# Returns transaction details for the success page
# ═══════════════════════════════════════════════════════════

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

    payment = (
        supabase_admin.table("payments")
        .select(
            "id, amount, status, payment_method, receipt_number, "
            "payment_date, reference, "
            "invoices("
            "  total_amount, amount_paid, status, "
            "  students(first_name, last_name), "
            "  terms(name)"
            "), "
            "schools(name)"
        )
        .eq("reference", reference)
        .maybe_single()
        .execute()
    )

    if not payment.data:
        raise HTTPException(status_code=404, detail="Transaction not found")

    pay     = payment.data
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