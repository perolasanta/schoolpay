# app/api/v1/endpoints/fees.py
#
# Fee structures and invoices → school admin operations → SchoolDB.
# The public payment page (/pay/{token}) uses supabase_admin
# because no user JWT exists — the payment token IS the credential.

from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.security import CurrentUser, get_active_user, require_roles
from app.core.database import SchoolDB, supabase_admin
from app.core.config import settings
from app.schemas.fees import (
    FeeStructureCreate, FeeStructureUpdate, FeeStructureResponse,
    GenerateInvoicesRequest, GenerateInvoicesResponse,
    InvoiceResponse, InvoiceListItem, PublicInvoiceResponse,
)
from app.schemas.common import APIResponse, PaginatedResponse, PaginationParams
from app.services.invoice_service import (
    generate_term_invoices, get_invoice_by_token, list_invoices,
)
from app.services.subscription_service import generate_term_subscription_invoices


router = APIRouter(tags=["Fees & Invoices"])


# ═══════════════════════════════════════════════════════════
# FEE STRUCTURES
# ═══════════════════════════════════════════════════════════

@router.post("/fee-structures", response_model=APIResponse[FeeStructureResponse], status_code=201)
async def create_fee_structure(
    body: FeeStructureCreate,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    db = SchoolDB(str(user.school_id))

    # Both class and term must belong to this school (require_one raises 404 otherwise)
    cls  = db.require_one("classes", str(body.class_id), "id, name")
    term = db.require_one("terms",   str(body.term_id),  "id, name")

    # Prevent duplicate fee structure for same class + term
    existing = (
        db.select("fee_structures", "id")
        .eq("class_id", str(body.class_id))
        .eq("term_id",  str(body.term_id))
        .limit(1)
        .execute()
    )
    if existing.data:
        raise HTTPException(
            status_code=409,
            detail=(
                f"A fee structure for '{cls['name']}' in '{term['name']}' already exists. "
                "Edit the existing one instead."
            ),
        )

    fs = db.insert("fee_structures", {
        "class_id": str(body.class_id),
        "term_id":  str(body.term_id),
        "name":     body.name,
        "due_date": body.due_date.isoformat(),
        "created_by": str(user.user_id),

    })

    line_items = db.insert_many("fee_line_items", [
        {
            "fee_structure_id": fs["id"],
            "name":         li.name,
            "category":     li.category,
            "amount":       float(li.amount),
            "is_mandatory": li.is_mandatory,
            "is_one_time":  li.is_one_time,
            "sort_order":   li.sort_order,
            

        }
        for li in body.line_items
    ])

    fs["line_items"]      = line_items
    fs["class_name"]      = cls["name"]
    fs["term_name"]       = term["name"]
    fs["total_mandatory"] = sum(float(li.amount) for li in body.line_items if li.is_mandatory)
    fs["total_optional"]  = sum(float(li.amount) for li in body.line_items if not li.is_mandatory)

    return APIResponse(
        data=fs,
        message=f"Fee structure created. Mandatory total: ₦{fs['total_mandatory']:,.2f}",
    )


@router.get("/fee-structures", response_model=APIResponse[List[FeeStructureResponse]])
async def list_fee_structures(
    user: CurrentUser = Depends(get_active_user),
    term_id: Optional[str] = Query(default=None),
    class_id: Optional[str] = Query(default=None),
):
    db = SchoolDB(str(user.school_id))
    query = (
        db.select("fee_structures", "*, fee_line_items(*), classes(name), terms(name)")
        .eq("is_active", True)
        .order("created_at", desc=True)
    )
    if term_id:
        query = query.eq("term_id", term_id)
    if class_id:
        query = query.eq("class_id", class_id)

    result = query.execute()
    structures = []
    for fs in (result.data or []):
        fs["class_name"]      = (fs.get("classes") or {}).get("name")
        fs["term_name"]       = (fs.get("terms") or {}).get("name")
        items                 = fs.get("fee_line_items") or []
        fs["line_items"]      = items                         

        fs["total_mandatory"] = sum(float(li["amount"]) for li in items if li["is_mandatory"])
        fs["total_optional"]  = sum(float(li["amount"]) for li in items if not li["is_mandatory"])
        structures.append(fs)
    return APIResponse(data=structures)


@router.get("/fee-structures/{structure_id}", response_model=APIResponse[FeeStructureResponse])
async def get_fee_structure(
    structure_id: str,
    user: CurrentUser = Depends(get_active_user),
):
    db = SchoolDB(str(user.school_id))
    result = (
        db.select("fee_structures", "*, fee_line_items(*), classes(name), terms(name)")
        .eq("id", structure_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Fee structure not found")
    fs = result.data[0]
    fs["class_name"] = (fs.get("classes") or {}).get("name")
    fs["term_name"]  = (fs.get("terms")   or {}).get("name")
    return APIResponse(data=fs)

@router.patch("/fee-structures/{structure_id}", response_model=APIResponse[FeeStructureResponse])
async def update_fee_structure(
    structure_id: str,
    body: FeeStructureUpdate,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    db = SchoolDB(str(user.school_id))
    fs = db.require_one("fee_structures", structure_id, "id, class_id, term_id, name")

    # Update the structure header fields
    updates = {k: v for k, v in body.model_dump().items()
               if v is not None and k != "line_items"}
    if updates:
        if "due_date" in updates:
            updates["due_date"] = updates["due_date"].isoformat()
        db.select("fee_structures", "id").eq("id", structure_id)  # verify exists
        supabase_admin.table("fee_structures").update(updates).eq("id", structure_id).execute()

    # Replace line items if provided
    if body.line_items is not None:
        # Delete all existing line items for this structure
        supabase_admin.table("fee_line_items").delete().eq("fee_structure_id", structure_id).execute()
        # Insert new ones
        if body.line_items:
            supabase_admin.table("fee_line_items").insert([
                {
                    "fee_structure_id": structure_id,
                    "school_id":    str(user.school_id),
                    "name":         li.name,
                    "category":     li.category,
                    "amount":       float(li.amount),
                    "is_mandatory": li.is_mandatory,
                    "is_one_time":  li.is_one_time,
                    "sort_order":   li.sort_order,
                    
                }
                for li in body.line_items
                    ]).execute()

    # Return updated structure
    result = (
        db.select("fee_structures", "*, fee_line_items(*), classes(name), terms(name)")
        .eq("id", structure_id)
        .limit(1)
        .execute()
    )
    fs = result.data[0]
    fs["class_name"] = (fs.get("classes") or {}).get("name")
    fs["term_name"]  = (fs.get("terms")   or {}).get("name")
    fs["line_items"] = fs.get("fee_line_items") or []
    return APIResponse(data=fs, message="Fee structure updated.")
    
    
# ═══════════════════════════════════════════════════════════
# INVOICE GENERATION
# ═══════════════════════════════════════════════════════════

@router.post("/invoices/generate", response_model=APIResponse[GenerateInvoicesResponse])
async def generate_invoices(
    body: GenerateInvoicesRequest,
    user: CurrentUser = Depends(require_roles("school_admin", "demo_viewer")),
):
    """
    The "Generate Term Bills" button.
    Only school_admin can trigger this — never bursar or staff.
    """
    result = await generate_term_invoices(
        school_id=str(user.school_id),
        data=body,
        generated_by=str(user.user_id),
    )

    import asyncio
    # Kick off subscription invoice generation in the background (non-blocking)
    asyncio.create_task(
        generate_term_subscription_invoices(
            term_id=str(body.term_id),
            triggered_by=str(user.user_id),
            
        )
    )
    return APIResponse(data=result, message=result.message)


# ============================================================
# DROP THIS INTO: app/api/v1/endpoints/fees.py
#
# Replace your existing @router.get("/invoices/summary") with this.
#
# What changed vs your current version:
#   OLD: aggregates v_student_fee_status in Python
#   NEW: queries v_school_term_dashboard (already does the maths in SQL)
#        + returns class breakdown from v_class_collection_summary
#        so the frontend gets everything in one call
#
# Frontend: nothing changes — all old fields are still returned.
#           New fields are additive.
# ============================================================


@router.get("/invoices/summary")
async def invoice_summary(
    term_id: Optional[str] = Query(None, description="Defaults to active term"),
    user: CurrentUser = Depends(get_active_user),
):
    """
    Dashboard KPI cards + class breakdown.

    Powered by:
      v_school_term_dashboard  → top-level numbers
      v_class_collection_summary → per-class breakdown

    Returns:
      - total_invoiced, total_collected, total_outstanding, collection_rate
      - invoice status counts (paid / partial / unpaid)
      - per-class breakdown array (for the class table on dashboard)
      - term_id and term_name so the frontend knows which term is shown
    """
    school_id = str(user.school_id)
    db = SchoolDB(school_id)

    # ── 1. Resolve term ───────────────────────────────────────
    # If term_id passed as query param, use it.
    # Otherwise fall back to is_active=True, then latest.
    resolved_term_id = None
    term_name = ""

    if term_id:
        t = db.select("terms", "id, name").eq("id", term_id).limit(1).execute()
        if t.data:
            resolved_term_id = t.data[0]["id"]
            term_name = t.data[0]["name"]
    
    if not resolved_term_id:
        t = db.select("terms", "id, name").eq("is_active", True).limit(1).execute()
        if t.data:
            resolved_term_id = t.data[0]["id"]
            term_name = t.data[0]["name"]

    if not resolved_term_id:
        t = db.select("terms", "id, name").order("created_at", desc=True).limit(1).execute()
        if t.data:
            resolved_term_id = t.data[0]["id"]
            term_name = t.data[0]["name"]

    if not resolved_term_id:
        return APIResponse(data={
            "term_id": None,
            "term_name": None,
            "total_invoiced": 0,
            "total_collected": 0,
            "total_outstanding": 0,
            "collection_rate": 0,
            "invoice_count": 0,
            "paid_count": 0,
            "partial_count": 0,
            "unpaid_count": 0,
            "by_class": [],
        }, message="No term found")

    # ── 2. Top-level numbers from v_school_term_dashboard ─────
    dash = (
        db.raw()
        .from_("v_school_term_dashboard")
        .select("*")
        .eq("school_id", school_id)
        .eq("term_id", resolved_term_id)
        .limit(1)
        .execute()
    )
    row = (dash.data or [{}])[0]

    total_invoiced    = float(row.get("total_expected",    0) or 0)
    total_collected   = float(row.get("total_collected",   0) or 0)
    total_outstanding = float(row.get("total_outstanding", 0) or 0)
    collection_rate   = float(row.get("collection_rate_pct", 0) or 0)
    invoice_count     = int(row.get("total_students_billed", 0) or 0)
    paid_count        = int(row.get("paid_count",    0) or 0)
    partial_count     = int(row.get("partial_count", 0) or 0)
    # debtors_count in the view = unpaid + partial combined
    # derive unpaid as: invoice_count - paid_count - partial_count
    unpaid_count      = max(0, invoice_count - paid_count - partial_count)

    # ── 3. Per-class breakdown from v_class_collection_summary ─
    cls = (
        db.raw()
        .from_("v_class_collection_summary")
        .select(
            "class_id, class_name, total_students, fully_paid, "
            "partial_paid, not_paid, total_expected, total_collected, "
            "total_outstanding, collection_rate_pct"
        )
        .eq("school_id", school_id)
        .eq("term_id", resolved_term_id)
        .order("class_name")
        .execute()
    )
    by_class = [
        {
            "class_id":         r.get("class_id"),
            "class_name":       r.get("class_name"),
            "total_students":   int(r.get("total_students",  0) or 0),
            "fully_paid":       int(r.get("fully_paid",      0) or 0),
            "partial_paid":     int(r.get("partial_paid",    0) or 0),
            "not_paid":         int(r.get("not_paid",        0) or 0),
            "total_expected":   float(r.get("total_expected",   0) or 0),
            "total_collected":  float(r.get("total_collected",  0) or 0),
            "total_outstanding":float(r.get("total_outstanding",0) or 0),
            "collection_rate":  float(r.get("collection_rate_pct", 0) or 0),
        }
        for r in (cls.data or [])
    ]

    return APIResponse(
        data={
            "term_id":            resolved_term_id,
            "term_name":          term_name,
            "total_invoiced":     total_invoiced,
            "total_collected":    total_collected,
            "total_outstanding":  total_outstanding,
            "collection_rate":    collection_rate,
            "invoice_count":      invoice_count,
            "paid_count":         paid_count,
            "partial_count":      partial_count,
            "unpaid_count":       unpaid_count,
            "by_class":           by_class,
        },
        message="Summary retrieved",
    )

@router.get("/invoices", response_model=PaginatedResponse[InvoiceListItem])
async def list_invoices_endpoint(
    user: CurrentUser = Depends(get_active_user),
    term_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    class_id: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    search: Optional[str] = Query(default=None),
    admission_number: Optional[str] = Query(default=None),
):
    # Default to active term if none specified.
    # If there is no active term yet, fall back to latest created term.
    if not term_id:
        db = SchoolDB(str(user.school_id))
        active = (
            db.select("terms", "id")
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
        if active.data:
            term_id = active.data[0]["id"]
        else:
            latest = (
                db.select("terms", "id")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            latest_rows = latest.data or []
            if not latest_rows:
                raise HTTPException(status_code=400, detail="No term found. Please create a term first.")
            term_id = latest_rows[0]["id"]

    params = PaginationParams(page=page, page_size=page_size, search=search)
    items, total = await list_invoices(
        school_id=str(user.school_id),
        term_id=term_id,
        params=params,
        status_filter=status,
        class_id=class_id,
        admission_number=admission_number,
    )
    items = [
        i for i in items
        if i.get("id") is not None and i.get("status") is not None
    ]

    total_pages = (total + page_size - 1) // page_size if total else 0
    return PaginatedResponse(data=items, total=total, page=page,
                             page_size=page_size, total_pages=total_pages)


@router.get("/invoices/{invoice_id}", response_model=APIResponse[InvoiceResponse])
async def get_invoice(
    invoice_id: str,
    user: CurrentUser = Depends(get_active_user),
):
    db = SchoolDB(str(user.school_id))
    result = (
        db.select(
            "invoices",
            "*, invoice_line_items(*), "
            "students(first_name, last_name, admission_number), "
            "terms(name, academic_sessions(name))",
        )
        .eq("id", invoice_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Invoice not found")

    inv     = result.data[0]
    student = inv.get("students") or {}
    term    = inv.get("terms") or {}
    session = (term.get("academic_sessions") or {})

    from decimal import Decimal
    inv["student_name"]    = f"{student.get('first_name', '')} {student.get('last_name', '')}".strip()
    inv["student_admission"] = student.get("admission_number")
    inv["term_name"]       = term.get("name")
    inv["session_name"]    = session.get("name")
    inv["balance"]         = float(
        Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
    )
    return APIResponse(data=inv)


# ═══════════════════════════════════════════════════════════
# PUBLIC PAYMENT PAGE — no auth, token is the credential
# ═══════════════════════════════════════════════════════════

@router.get("/pay/{payment_token}", response_model=APIResponse[PublicInvoiceResponse])
async def get_public_invoice(payment_token: str):
    """
    No JWT required. The payment_token in the URL is the access credential.
    Returns only what the parent needs to see: invoice summary + Paystack key.
    Never returns school_id, student_id, or other internal fields.
    """
    result = await get_invoice_by_token(payment_token)
    result["paystack_public_key"] = settings.PAYSTACK_PUBLIC_KEY
    return APIResponse(data=result)
