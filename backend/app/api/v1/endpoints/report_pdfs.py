# app/api/v1/endpoints/report_pdfs.py
#
# Three PDF download endpoints.
# Registration in router.py:
#
#   from app.api.v1.endpoints import report_pdfs
#   api_router.include_router(report_pdfs.router, prefix="/reports", tags=["Report PDFs"])
#
# Endpoints:
#   GET /api/v1/reports/pdf/term-summary
#   GET /api/v1/reports/pdf/contact-sheet        ← the bursar tool
#   GET /api/v1/reports/pdf/class-revenue
#
# All require login. school_id always from JWT.

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response

from app.core.database import SchoolDB, supabase_admin
from app.core.security import get_active_user, CurrentUser
from app.services.pdf_service import (
    generate_term_summary_pdf,
    generate_contact_sheet_pdf,
    generate_class_revenue_pdf,
)

router = APIRouter()


# ── Shared helpers ────────────────────────────────────────────

def _resolve_term(db: SchoolDB, school_id: str, term_id: Optional[str]) -> dict:
    """Return term dict or raise 404. Falls back to active term."""
    if term_id:
        r = db.select("terms", "id, name").eq("id", term_id).limit(1).execute()
    else:
        r = db.select("terms", "id, name").eq("is_active", True).limit(1).execute()
        if not r.data:
            r = db.select("terms", "id, name").order("created_at", desc=True).limit(1).execute()
    if not r.data:
        raise HTTPException(status_code=404, detail="No term found.")
    return r.data[0]


<<<<<<< Updated upstream
def _get_school_info(school_id: str) -> dict:
    r = (
        supabase_admin.from_("schools")
        .select("name, logo_url")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
=======
def _get_school_branding(school_id: str) -> dict:
    r = supabase_admin.from_("schools").select("name, logo_url").eq("id", school_id).limit(1).execute()
>>>>>>> Stashed changes
    return (r.data or [{}])[0]


def _get_summary(db: SchoolDB, school_id: str, term_id: str) -> dict:
    """
    Aggregate invoice data using the same views as fees.py invoice_summary.
    v_school_term_dashboard  → top-level numbers
    v_class_collection_summary → per-class breakdown
    No direct invoices table query — avoids column name issues.
    """
    # Top-level numbers
    dash = (
        db.raw()
        .from_("v_school_term_dashboard")
        .select("*")
        .eq("school_id", school_id)
        .eq("term_id", term_id)
        .limit(1)
        .execute()
    )
    row = (dash.data or [{}])[0]

    total_invoiced    = float(row.get("total_expected",    0) or 0)
    total_collected   = float(row.get("total_collected",   0) or 0)
    total_outstanding = float(row.get("total_outstanding", 0) or 0)
    rate              = float(row.get("collection_rate_pct", 0) or 0)
    invoice_count     = int(row.get("total_students_billed", 0) or 0)
    paid_count        = int(row.get("paid_count",    0) or 0)
    partial_count     = int(row.get("partial_count", 0) or 0)
    unpaid_count      = max(0, invoice_count - paid_count - partial_count)

    # Per-class breakdown
    cls = (
        db.raw()
        .from_("v_class_collection_summary")
        .select("class_id, class_name, total_students, fully_paid, partial_paid, "
                "not_paid, total_expected, total_collected, total_outstanding, collection_rate_pct")
        .eq("school_id", school_id)
        .eq("term_id", term_id)
        .order("class_name")
        .execute()
    )
    by_class = [
        {
            "class_id":          r.get("class_id"),
            "class_name":        r.get("class_name"),
            "total_students":    int(r.get("total_students",  0) or 0),
            "fully_paid":        int(r.get("fully_paid",      0) or 0),
            "partial_paid":      int(r.get("partial_paid",    0) or 0),
            "not_paid":          int(r.get("not_paid",        0) or 0),
            "total_expected":    float(r.get("total_expected",   0) or 0),
            "total_collected":   float(r.get("total_collected",  0) or 0),
            "total_outstanding": float(r.get("total_outstanding",0) or 0),
            "collection_rate":   float(r.get("collection_rate_pct", 0) or 0),
        }
        for r in (cls.data or [])
    ]

    return {
        "total_invoiced": total_invoiced, "total_collected": total_collected,
        "total_outstanding": total_outstanding, "collection_rate": rate,
        "invoice_count": invoice_count, "paid_count": paid_count,
        "partial_count": partial_count, "unpaid_count": unpaid_count,
        "by_class": by_class,
    }


def _get_defaulters(db: SchoolDB, school_id: str, term_id: str,
                    class_id: Optional[str] = None) -> list:
    """Fetch defaulters from v_student_fee_status."""
    # Filter on payment_status only — balance may be computed and unfiltered by PostgREST
    query = (
        db.raw()
        .from_("v_student_fee_status")
        .select("student_id, full_name, admission_number, class_name, class_id, "
                "guardian_phone, total_amount, amount_paid, balance, arrears_amount, payment_status")
        .eq("school_id", school_id)
        .eq("term_id", term_id)
        .in_("payment_status", ["unpaid", "partial"])
    )
    if class_id:
        query = query.eq("class_id", class_id)

    result = query.execute()
    rows = result.data or []

    # Compute balance in Python if the column came back null
    def _bal(r):
        b = r.get("balance")
        if b is not None:
            return float(b)
        return float(r.get("total_amount") or 0) - float(r.get("amount_paid") or 0)

    # Sort by highest balance first in Python
    rows = sorted([r for r in rows if r.get("full_name")], key=_bal, reverse=True)

    return [
        {
            "student_name":     r.get("full_name", ""),
            "admission_number": r.get("admission_number"),
            "class_name":       r.get("class_name", ""),
            "guardian_phone":   r.get("guardian_phone", ""),
            "total_amount":     float(r.get("total_amount") or 0),
            "amount_paid":      float(r.get("amount_paid")  or 0),
            "balance":          _bal(r),
        }
        for r in rows
    ]


def _pdf_response(pdf_bytes: bytes, filename: str) -> Response:
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ─────────────────────────────────────────────────────────────
# GET /api/v1/reports/pdf/term-summary
# ─────────────────────────────────────────────────────────────

@router.get("/pdf/term-summary", summary="Download Term Financial Summary PDF")
async def download_term_summary(
    term_id: Optional[str] = Query(None),
    user: CurrentUser = Depends(get_active_user),
):
    school_id = str(user.school_id)
    db        = SchoolDB(school_id)

<<<<<<< Updated upstream
    term    = _resolve_term(db, school_id, term_id)
    school  = _get_school_info(school_id)          # <-- changed
    summary = _get_summary(db, school_id, term["id"])
=======
    term        = _resolve_term(db, school_id, term_id)
    school = _get_school_branding(school_id)
    school_name = school.get("name", "")
    summary     = _get_summary(db, school_id, term["id"])
>>>>>>> Stashed changes

    defaulters = _get_defaulters(db, school_id, term["id"])
    summary["top_defaulters"] = defaulters[:10]

    safe_term = term["name"].replace(" ", "-").replace("/", "-")
<<<<<<< Updated upstream
    pdf = generate_term_summary_pdf(
        school["name"], term["name"], summary,
        school_logo_url=school.get("logo_url"),      # <-- added
    )
=======
    pdf       = generate_term_summary_pdf(school_name, term["name"], summary, school.get("logo_url", ""))
>>>>>>> Stashed changes
    return _pdf_response(pdf, f"term-summary-{safe_term}.pdf")

# ─────────────────────────────────────────────────────────────
# GET /api/v1/reports/pdf/contact-sheet
# ─────────────────────────────────────────────────────────────

@router.get("/pdf/contact-sheet", summary="Download Defaulters Contact Sheet PDF")
async def download_contact_sheet(
    term_id:  Optional[str] = Query(None),
    class_id: Optional[str] = Query(None, description="Filter by class"),
    user: CurrentUser = Depends(get_active_user),
):
    school_id = str(user.school_id)
    db        = SchoolDB(school_id)

<<<<<<< Updated upstream
    term       = _resolve_term(db, school_id, term_id)
    school     = _get_school_info(school_id)          # <-- changed
    defaulters = _get_defaulters(db, school_id, term["id"], class_id)

    safe_term = term["name"].replace(" ", "-").replace("/", "-")
    pdf = generate_contact_sheet_pdf(
        school["name"], term["name"], defaulters,
        school_logo_url=school.get("logo_url"),        # <-- added
    )
=======
    term        = _resolve_term(db, school_id, term_id)
    school = _get_school_branding(school_id)
    school_name = school.get("name", "")
    defaulters  = _get_defaulters(db, school_id, term["id"], class_id)

    safe_term = term["name"].replace(" ", "-").replace("/", "-")
    pdf       = generate_contact_sheet_pdf(school_name, term["name"], defaulters, school.get("logo_url", ""))
>>>>>>> Stashed changes
    return _pdf_response(pdf, f"contact-sheet-{safe_term}.pdf")


# ─────────────────────────────────────────────────────────────
# GET /api/v1/reports/pdf/class-revenue
# ─────────────────────────────────────────────────────────────

@router.get("/pdf/class-revenue", summary="Download Class Revenue Report PDF")
async def download_class_revenue(
    term_id: Optional[str] = Query(None),
    user: CurrentUser = Depends(get_active_user),
):
    school_id = str(user.school_id)
    db        = SchoolDB(school_id)

<<<<<<< Updated upstream
    term    = _resolve_term(db, school_id, term_id)
    school  = _get_school_info(school_id)             # <-- changed
    summary = _get_summary(db, school_id, term["id"])

    safe_term = term["name"].replace(" ", "-").replace("/", "-")
    pdf = generate_class_revenue_pdf(
        school_name       = school["name"],
        term_name         = term["name"],
        by_class          = summary["by_class"],
        collection_rate   = summary["collection_rate"],
        total_expected    = summary["total_invoiced"],
        total_collected   = summary["total_collected"],
        total_outstanding = summary["total_outstanding"],
        school_logo_url   = school.get("logo_url"),    # <-- added
=======
    term        = _resolve_term(db, school_id, term_id)
    school = _get_school_branding(school_id)
    school_name = school.get("name", "")
    summary     = _get_summary(db, school_id, term["id"])

    safe_term = term["name"].replace(" ", "-").replace("/", "-")
    pdf = generate_class_revenue_pdf(
        school_name      = school_name,
        term_name        = term["name"],
        by_class         = summary["by_class"],
        collection_rate  = summary["collection_rate"],
        total_expected   = summary["total_invoiced"],
        total_collected  = summary["total_collected"],
        total_outstanding= summary["total_outstanding"],
        school_logo_url  = school.get("logo_url", ""),
>>>>>>> Stashed changes
    )
    return _pdf_response(pdf, f"class-revenue-{safe_term}.pdf")
