# app/api/v1/endpoints/schools.py
#
# School profile + referral endpoints.

from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel, EmailStr

from app.core.security import CurrentUser, get_active_user, require_roles
from app.core.database import supabase_admin, SchoolDB
from app.core.constants import ALLOWED_TYPES, MAX_SIZE_BYTES
from app.services.school_mode_service import is_demo, online_payments_enabled
from app.utils.phone import normalize_phone
from app.schemas.common import APIResponse
from app.services.activity_service import log_activity

router = APIRouter(prefix="/schools", tags=["Schools"])


class SchoolProfileUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    state: Optional[str] = None
    require_transfer_approval: Optional[bool] = None


class AcceptTermsRequest(BaseModel):
    tos_version: str


class UpdateDemoPhoneRequest(BaseModel):
    phone: str


# GET /schools/current
# Returns basic school state used by the frontend to determine
# demo mode, subscription state, and expiry banners.

@router.get("/current")
async def get_current_school(
    user: CurrentUser = Depends(get_active_user),
):
    school_id = str(user.school_id)

    result = (
        supabase_admin.table("schools")
        .select(
            "id, name, mode, demo_expires_at, subscription_status, "
            "demo_notification_phone, demo_sms_count, demo_sms_cap, logo_url, "
            "require_transfer_approval, online_payments_enabled"
        )
        .eq("id", school_id)
        .limit(1)
        .execute()
    )

    if not result.data:
        raise HTTPException(status_code=404, detail="School not found")

    return APIResponse(data=result.data[0])


@router.patch("/demo/notification-phone")
async def update_demo_notification_phone(
    body: UpdateDemoPhoneRequest,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar", "accountant", "demo_viewer")),
):
    school_id = str(user.school_id)
    if not is_demo(school_id):
        raise HTTPException(status_code=403, detail="Not a demo school")

    phone = normalize_phone(body.phone)
    if not phone:
        raise HTTPException(status_code=400, detail="Invalid phone number")

    res = (
        supabase_admin.table("schools")
        .update({"demo_notification_phone": phone})
        .eq("id", school_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="School not found")
    return APIResponse(data={"demo_notification_phone": phone}, message="Demo phone updated")

@router.get("/profile")
async def get_school_profile(
    user: CurrentUser = Depends(get_active_user),
):
    school_id = str(user.school_id)
    result = (
        supabase_admin.table("schools")
        .select("id, name, email, phone, address, state, logo_url, require_transfer_approval, online_payments_enabled")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="School not found")
    profile = dict(result.data[0])
    profile["online_payments_enabled"] = online_payments_enabled(school_id)
    return APIResponse(data=profile)


@router.patch("/profile")
async def update_school_profile(
    body: SchoolProfileUpdate,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    school_id = str(user.school_id)
    old_setting = None
    setting_changed = False
    if "require_transfer_approval" in updates:
        current = (
            supabase_admin.table("schools")
            .select("require_transfer_approval")
            .eq("id", school_id)
            .limit(1)
            .execute()
        )
        old_setting = bool(current.data[0].get("require_transfer_approval")) if current.data else False
        setting_changed = old_setting != updates["require_transfer_approval"]
    res = (
        supabase_admin.table("schools")
        .update(updates)
        .eq("id", school_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="School not found")
    if setting_changed:
        await log_activity(
            school_id=school_id,
            user_id=str(user.user_id),
            action="school.settings_updated",
            entity_type="school",
            entity_id=school_id,
            metadata={"require_transfer_approval": {"old": old_setting, "new": updates["require_transfer_approval"]}},
        )
    updated_profile = dict(res.data[0])
    updated_profile["online_payments_enabled"] = online_payments_enabled(school_id)
    return APIResponse(data=updated_profile, message="Profile updated")


@router.post("/logo")
async def upload_school_logo(
    file: UploadFile = File(...),
    current_user=Depends(require_roles("school_admin")),  # restrict to school admins
):
    school_id = current_user["school_id"]

    # Validate type
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Logo must be PNG, JPEG, or WebP",
        )

    contents = await file.read()

    # Validate size
    if len(contents) > MAX_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="Logo must be under 2MB")

    # Determine extension from content type
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[
        file.content_type
    ]
    storage_path = f"{school_id}/logo.{ext}"

    # Upload to Supabase Storage (upsert = true replaces any existing logo)
    supabase_admin.storage.from_("school-logos").upload(
        path=storage_path,
        file=contents,
        file_options={"content-type": file.content_type, "upsert": "true"},
    )

    # Get the public URL
    public_url = supabase_admin.storage.from_("school-logos").get_public_url(
        storage_path
    )

    # Save to schools.logo_url
    SchoolDB(school_id).table("schools").update(
        {"logo_url": public_url}
    ).eq("id", school_id).execute()

    # Log for audit trail, matching your activity_logs pattern
    SchoolDB(school_id).table("activity_logs").insert(
        {
            "school_id": school_id,
            "user_id": current_user["id"],
            "action": "logo_updated",
            "details": {"logo_url": public_url},
        }
    ).execute()

    return {"logo_url": public_url}


@router.delete("/logo")
async def remove_school_logo(
    current_user=Depends(require_roles("school_admin")),
):
    school_id = current_user["school_id"]

    SchoolDB(school_id).table("schools").update(
        {"logo_url": None}
    ).eq("id", school_id).execute()

    return {"message": "Logo removed"}

@router.post("/accept-terms")
async def accept_terms(
    body: AcceptTermsRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    school_id = str(user.school_id)
    res = (
        supabase_admin.table("schools")
        .update({
            "tos_accepted_at": datetime.now(timezone.utc).isoformat(),
            "tos_version": body.tos_version,
        })
        .eq("id", school_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="School not found")
    return APIResponse(data=res.data[0], message="Terms accepted")


# GET /schools/referral
# Returns the school's referral code and credit status.
# School admin and bursar can see this.
@router.get("/referral")
async def get_referral_info(
    user: CurrentUser = Depends(require_roles("school_admin", "bursar")),
):
    """
    Returns referral code and current credit balance for the school.
    Used by the ReferralCard component on Dashboard and Settings pages.
    """
    school_id = str(user.school_id)

    result = (
        supabase_admin.table("schools")
        .select(
            "referral_code, total_referrals_made, "
            "referral_credit_students, referral_free_terms, "
            "referral_credit_expires_at"
        )
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="School not found")

    school = result.data[0]

    # Count pending referrals (referred but not yet qualified)
    pending = (
        supabase_admin.table("referrals")
        .select("id", count="exact")
        .eq("referring_school_id", school_id)
        .eq("status", "pending")
        .execute()
    )

    return APIResponse(data={
        "referral_code":              school.get("referral_code"),
        "total_referrals_made":       school.get("total_referrals_made") or 0,
        "pending_referrals":          pending.count or 0,
        "referral_credit_students":   school.get("referral_credit_students") or 0,
        "referral_free_terms":        school.get("referral_free_terms") or 0,
        "referral_credit_expires_at": school.get("referral_credit_expires_at"),
    })
