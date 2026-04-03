# ============================================================
# app/api/v1/endpoints/auth.py
#
# LEARNING NOTE: Routes are THIN. They do three things only:
# 1. Declare the HTTP method and path
# 2. Validate the request body (Pydantic does this automatically)
# 3. Call a service and return the result
#
# Business logic NEVER lives in routes.
# ============================================================

from fastapi import APIRouter, Depends, Request, HTTPException, status
from app.schemas.auth import (
    LoginRequest,
    TokenResponse,
    RefreshRequest,
    ChangePasswordRequest,
    PasswordStatusResponse,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from app.schemas.common import APIResponse
from app.services.auth_service import (
    login_user,
    refresh_access_token,
    change_password,
    get_password_status,
    send_password_reset_email,
    reset_password_with_token,
)
from app.core.security import get_current_user, CurrentUser

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=APIResponse[TokenResponse])
async def login(request: Request, body: LoginRequest):
    """
    Login endpoint. Returns JWT access + refresh tokens.

    The access token contains: user_id, school_id, role.
    Every protected endpoint reads school_id from this token —
    never from the request body. This prevents school-switching attacks.
    """
    result = await login_user(body)
    return APIResponse(data=result, message="Login successful")


@router.post("/refresh", response_model=APIResponse[TokenResponse])
async def refresh(body: RefreshRequest):
    """
    Exchange a refresh token for a new access token.
    Frontend calls this automatically when access token expires.
    """
    result = await refresh_access_token(body.refresh_token)
    return APIResponse(data=result, message="Token refreshed")


@router.get("/me", response_model=APIResponse[dict])
async def get_me(user: CurrentUser = Depends(get_current_user)):
    """Returns the currently logged-in user's profile from the token."""
    return APIResponse(data={
        "user_id": str(user.user_id),
        "school_id": str(user.school_id),
        "role": user.role,
        "email": user.email,
        "full_name": user.full_name,
    })


@router.post("/logout")
async def logout(user: CurrentUser = Depends(get_current_user)):
    """
    Logout. JWTs are stateless — we can't truly invalidate them.
    The frontend deletes the token from storage.
    For production, add a token blacklist in Redis.
    """
    return APIResponse(message="Logged out successfully")


@router.get("/password-status", response_model=APIResponse[PasswordStatusResponse])
async def password_status(user: CurrentUser = Depends(get_current_user)):
    """
    Returns whether the current user must change their password.
    Frontend calls this after login and on app load.
    """
    result = await get_password_status(user)
    return APIResponse(data=result, message="Password status fetched")


@router.post("/change-password", response_model=APIResponse[dict])
async def change_password_endpoint(
    body: ChangePasswordRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """
    Change password for the logged-in user.
    Supports both first-time forced change and normal change.
    """
    if body.new_password != body.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match.",
        )
    result = await change_password(
        current_user=user,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    return APIResponse(data=result, message="Password changed successfully")


@router.post("/forgot-password", response_model=APIResponse[dict])
async def forgot_password(body: ForgotPasswordRequest):
    """
    Trigger a password reset email. Always returns success.
    """
    result = await send_password_reset_email(body.email)
    return APIResponse(data=result, message="If the email exists, reset instructions were sent.")


@router.post("/reset-password", response_model=APIResponse[dict])
async def reset_password(body: ResetPasswordRequest):
    """
    Reset password using a Supabase recovery token.
    """
    if body.new_password != body.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match.",
        )
    result = await reset_password_with_token(
        access_token=body.access_token,
        new_password=body.new_password,
    )
    return APIResponse(data=result, message="Password reset successfully")
