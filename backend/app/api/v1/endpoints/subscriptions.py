# app/api/v1/endpoints/subscriptions.py
#
# School-facing subscription endpoints.

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.core.database import supabase_admin
from app.core.security import CurrentUser, require_roles
from app.utils.subscription_invoice_pdf import generate_subscription_invoice_pdf

router = APIRouter(prefix="/subscriptions", tags=["Subscriptions"])


@router.get("/current")
async def get_current_subscription(
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "accountant", "demo_viewer")),
):
    school_id = str(user.school_id)
    res = (
        supabase_admin.table("platform_subscriptions")
        .select("*")
        .eq("school_id", school_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    sub = res.data[0] if res.data else None
    if not sub:
        return {"success": True, "data": None}
    return {"success": True, "data": sub}


@router.get("/bank-details")
async def get_subscription_bank_details(
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "accountant", "demo_viewer")),
):
    row = (
        supabase_admin.table("platform_settings")
        .select("bank_name, bank_account_name, bank_account_number, paystack_payment_link")
        .eq("id", 1)
        .maybe_single()
        .execute()
    )
    return {"success": True, "data": row.data or {}}


@router.get("/{sub_id}/invoice")
async def download_subscription_invoice(
    sub_id: str,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "accountant", "demo_viewer")),
):
    school_id = str(user.school_id)
    sub = (
        supabase_admin.table("platform_subscriptions")
        .select("*")
        .eq("id", sub_id)
        .eq("school_id", school_id)
        .limit(1)
        .execute()
    )
    if not sub.data:
        raise HTTPException(status_code=404, detail="Subscription not found")
    school = (
        supabase_admin.table("schools")
        .select("name")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    school_name = (school.data or [{}])[0].get("name", "Your School")
    settings_row = (
        supabase_admin.table("platform_settings")
        .select("bank_name, bank_account_name, bank_account_number")
        .eq("id", 1)
        .maybe_single()
        .execute()
    )
    pdf_bytes = generate_subscription_invoice_pdf(
        school_name=school_name,
        sub=sub.data[0],
        bank=settings_row.data or {},
    )
    filename = f"schoolpay-subscription-{sub_id}.pdf"
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
