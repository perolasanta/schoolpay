from fastapi import APIRouter, Query, Request, HTTPException
from fastapi.responses import PlainTextResponse
import hashlib, hmac
from app.core.config import settings
from app.core.database import supabase_admin

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.get("/whatsapp")
async def verify_whatsapp_webhook(
    hub_mode: str = Query(..., alias="hub.mode"),
    hub_verify_token: str = Query(..., alias="hub.verify_token"),
    hub_challenge: str = Query(..., alias="hub.challenge"),
):

    if hub_mode == "subscribe" and hub_verify_token == settings.WHATSAPP_CLOUD_WEBHOOK_VERIFY_TOKEN:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/whatsapp")
async def receive_whatsapp_status(request: Request):
    if not settings.WHATSAPP_CLOUD_APP_SECRET:
        raise HTTPException(status_code=503, detail="WhatsApp webhook is not configured")

    body = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(
        settings.WHATSAPP_CLOUD_APP_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=403, detail="Invalid signature")

    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for status_update in change.get("value", {}).get("statuses", []):
                wamid = status_update.get("id")
                new_status = status_update.get("status")  # sent|delivered|read|failed
                if wamid and new_status:
                    supabase_admin.table("notification_logs").update(
                        {"whatsapp_status": new_status}
                    ).eq("provider_ref", wamid).execute()
    return {"status": "ok"}
