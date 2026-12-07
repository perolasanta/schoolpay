"""Approval, release, immutable snapshot and public-link workflow for report cards."""
from datetime import datetime, timezone
import hashlib
import logging
import secrets
from typing import Any, Optional
from fastapi import HTTPException, status
from app.core.database import supabase_admin
from app.core.module_guard import require_module
from app.core.security import CurrentUser
from app.services.activity_service import log_activity
from app.services import report_results_service as results
from app.services.grade_scale_service import DEFAULT_SCALE_NAME
from app.services.report_position_service import effective_show_position
from app.utils.report_templates import build_card

logger = logging.getLogger(__name__)

LOCKED = {"submitted", "reviewed", "approved", "released"}
LEGAL = {"submit": ("draft", "submitted"), "review": ("submitted", "reviewed"),
         "approve": ("reviewed", "approved"), "approve_class": ("submitted", "approved"),
         "release": ("approved", "released"),
         "return_to_draft": (None, "draft"), "reopen": (None, "draft")}

def _rows(result): return list(getattr(result, "data", None) or [])
def _sid(user): return str(user.school_id)
def _fail(code, detail): raise HTTPException(status_code=code, detail=detail)
def _now(): return datetime.now(timezone.utc).isoformat()
def _get_card(school_id, student_id, term_id):
    rows = _rows(supabase_admin.table("report_cards").select("*").eq("school_id", school_id).eq("student_id", student_id).eq("term_id", term_id).limit(1).execute())
    return rows[0] if rows else None

def _event(user, card, old, new, action, reason=None):
    supabase_admin.table("report_card_events").insert({"school_id": _sid(user), "report_card_id": card["id"], "student_id": card["student_id"], "term_id": card["term_id"], "from_status": old, "to_status": new, "action": action, "actor_id": str(user.user_id), "actor_role": user.role, "reason": reason}).execute()

async def _access(user, write=True):
    return await require_module("report_cards", write=write)(user)

async def _context(user, term_id, student_id):
    term = _rows(supabase_admin.table("terms").select("*").eq("school_id", _sid(user)).eq("id", term_id).limit(1).execute())
    if not term: _fail(404, "term_not_found: The selected term was not found.")
    enroll = _rows(supabase_admin.table("student_enrollments").select("*").eq("school_id", _sid(user)).eq("student_id", student_id).eq("session_id", term[0]["session_id"]).eq("is_active", True).limit(1).execute())
    if not enroll: _fail(404, "student_not_enrolled: The student is not enrolled for this term.")
    return term[0], enroll[0]

async def _ensure_card(user, term_id, student_id):
    card = _get_card(_sid(user), student_id, term_id)
    if card: return card
    term, enrollment = await _context(user, term_id, student_id)
    payload = {"school_id": _sid(user), "student_id": student_id, "term_id": term_id, "session_id": term["session_id"], "class_id": enrollment["class_id"], "arm": enrollment.get("arm"), "status": "draft", "revision": 1}
    rows = _rows(supabase_admin.table("report_cards").insert(payload).execute())
    return rows[0] if rows else payload

def _fee_status(user, student_id, term_id):
    """Fee status using the same balance logic as the Debtors page."""
    from app.services.invoice_service import outstanding_balance_for
    return outstanding_balance_for(_sid(user), student_id, term_id, supabase_admin)


async def _fee_held(user, student_id, term_id):
    status = _fee_status(user, student_id, term_id)
    balance = status["balance"]
    if balance > 0:
        return True, f"Your outstanding fee balance is ₦{balance:,.2f}. This report card will stay Approved until the balance is cleared."
    return False, None

async def _snapshot(user, card):
    result = await results.get_results(user, card["term_id"], card["class_id"], card.get("arm"))
    student = next((x for x in result.get("students", []) if str(x.get("student_id")) == str(card["student_id"])), None)
    if not student: _fail(409, "student_not_in_results: The student has no results for this term.")
    rendered = build_card(result, str(card["student_id"]))
    frozen = {"card": rendered, "school": result.get("school"), "session": result.get("session"), "term": result.get("term"), "class": result.get("class"), "settings": result.get("settings"), "show_position": result.get("show_position", rendered.get("show_position")), "student": student, "remarks": result.get("remarks", {}).get(str(card["student_id"])), "number_in_class": result.get("number_in_class"), "subjects": result.get("subjects"), "grading": result.get("grading")}
    rows = _rows(supabase_admin.table("report_card_snapshots").insert({"school_id": _sid(user), "report_card_id": card["id"], "revision": card.get("revision", 1), "snapshot": frozen}).execute())
    return rows[0] if rows else None

async def transition(user: CurrentUser, action: str, term_id: str, student_id: str, reason: Optional[str] = None) -> dict:
    await _access(user, True)
    if user.role not in {"school_admin", "teacher"}: _fail(403, "report_card_workflow_role_denied: You do not have permission to change report card stages.")
    if action not in LEGAL: _fail(400, "unknown_workflow_action: This action is not recognised. Refresh the page and try again.")
    if action in {"return_to_draft", "reopen"} and (not reason or not reason.strip()): _fail(400, "reason_required: Please enter a reason before continuing.")
    card = await _ensure_card(user, term_id, student_id); old = card.get("status", "draft")
    expected, new = LEGAL[action]
    if action == "return_to_draft": expected = {"submitted", "reviewed"}
    if action == "reopen": expected = {"approved", "released"}
    if old not in (expected if isinstance(expected, set) else {expected}): _fail(409, "invalid_transition: This report card has already moved to another stage. Refresh the page.")
    term, enrollment = await _context(user, term_id, student_id)
    if action == "submit":
        settings_rows = _rows(supabase_admin.table("report_settings").select("id").eq("school_id", _sid(user)).limit(1).execute())
        if not settings_rows: _fail(409, "report_settings_required: Report card settings must be saved before a class can be submitted.")
        scales = _rows(supabase_admin.table("grade_scales").select("id").eq("school_id", _sid(user)).eq("is_default", True).limit(1).execute())
        if not scales: _fail(409, "default_grade_scale_required: A default grade scale must be set before a class can be submitted.")
        if user.role == "teacher":
            assigned = _rows(supabase_admin.table("class_teacher_assignments").select("id").eq("school_id", _sid(user)).eq("user_id", str(user.user_id)).eq("class_id", enrollment["class_id"]).eq("session_id", term["session_id"]).eq("is_active", True).execute())
            if not assigned: _fail(403, "class_teacher_required: Only the class teacher of this arm may submit these cards.")
        data = await results.get_results(user, term_id, enrollment["class_id"], enrollment.get("arm"))
        student = next((x for x in data.get("students", []) if str(x.get("student_id")) == student_id), None)
        if not student or not student.get("complete"): _fail(409, "missing_scores: Some students are incomplete and cannot be submitted until all their scores are entered.")
        if _positions_on(_sid(user), str(enrollment["class_id"])):
            incomplete = [s for s in data.get("students", []) if not s.get("complete")]
            if incomplete:
                _fail(409, "arm_incomplete: Submit class needs every student in the arm to be complete. Missing scores: "
                      + _missing_text(incomplete) + ". Enter the missing scores before submitting.")
    if action in {"approve", "approve_class"} and user.role == "school_admin" and _positions_on(_sid(user), str(enrollment["class_id"])):
        data = await results.get_results(user, term_id, enrollment["class_id"], enrollment.get("arm"))
        roster = {str(s["student_id"]): s for s in data.get("students", [])}
        cards = _rows(supabase_admin.table("report_cards").select("student_id,status")
                      .eq("school_id", _sid(user)).eq("term_id", term_id)
                      .eq("class_id", enrollment["class_id"]).execute())
        status_by = {str(c["student_id"]): c.get("status", "draft") for c in cards}
        in_progress = [roster[sid] for sid in roster if status_by.get(sid, "draft") == "draft"]
        if in_progress:
            names = ", ".join(str(s.get("full_name") or s["student_id"]) for s in in_progress)
            _fail(409, "arm_in_progress: Approve class needs every student to be submitted first. Still in progress: " + names + ".")
    if action == "release" and user.role == "school_admin" and _positions_on(_sid(user), str(enrollment["class_id"])):
        data = await results.get_results(user, term_id, enrollment["class_id"], enrollment.get("arm"))
        roster = {str(s["student_id"]): s for s in data.get("students", [])}
        cards = _rows(supabase_admin.table("report_cards").select("student_id,status,arm")
                      .eq("school_id", _sid(user)).eq("term_id", term_id)
                      .eq("class_id", enrollment["class_id"]).execute())
        status_by = {
            str(card["student_id"]): card.get("status", "draft")
            for card in cards
            if (card.get("arm") or None) == (enrollment.get("arm") or None)
        }
        not_approved = [
            roster[student_id] for student_id in roster
            if status_by.get(student_id, "draft") not in {"approved", "released"}
        ]
        if not_approved:
            names = ", ".join(str(s.get("full_name") or s["student_id"]) for s in not_approved)
            _fail(409, "arm_not_approved: Release approved cards needs every student in the arm to be approved first. Not approved: " + names + ".")
    if action in {"review", "approve", "approve_class", "release", "reopen", "return_to_draft", "recheck_holds"} and user.role != "school_admin": _fail(403, "school_admin_required: Only a school administrator can perform this action.")
    event_reason = reason
    payload = {"status": new, "updated_at": _now()}
    if action == "submit": payload.update(submitted_by=str(user.user_id), submitted_at=_now())
    elif action == "review": payload.update(reviewed_by=str(user.user_id), reviewed_at=_now())
    elif action == "approve":
        snap = await _snapshot(user, card); payload.update(approved_by=str(user.user_id), approved_at=_now(), current_snapshot_id=(snap or {}).get("id"))
    elif action == "approve_class":
        # Review and approval are one administrator action. The snapshot is
        # taken once, from the whole arm, at approval.
        snap = await _snapshot(user, card)
        payload.update(
            reviewed_by=str(user.user_id), reviewed_at=_now(),
            approved_by=str(user.user_id), approved_at=_now(),
            current_snapshot_id=(snap or {}).get("id"),
        )
    elif action == "release":
        settings_rows = _rows(supabase_admin.table("report_settings").select("hold_until_fees_cleared").eq("school_id", _sid(user)).limit(1).execute())
        fee_notice = None
        event_reason = reason
        if settings_rows and settings_rows[0].get("hold_until_fees_cleared"):
            fee = _fee_status(user, student_id, term_id)
            if fee.get("balance", 0) > 0:
                hold_reason = f"Your outstanding fee balance is ₦{fee['balance']:,.2f}. This report card will stay Approved until the balance is cleared."
                payload = {"hold_reason": hold_reason, "hold_checked_at": _now(), "updated_at": _now()}
                supabase_admin.table("report_cards").update(payload).eq("id", card["id"]).eq("school_id", _sid(user)).execute(); _event(user, card, old, old, "hold", hold_reason)
                return {**card, **payload, "status": old, "outcome": "held", "reason": hold_reason}
            if not fee.get("has_invoice"):
                fee_notice = "No invoice for this term, fee status unknown"
                event_reason = fee_notice
        # report_cards has no fee_status_notice column: the notice belongs in the
        # event history and in the response, never in this UPDATE payload.
        payload.update(released_by=str(user.user_id), released_at=_now(), public_token=secrets.token_urlsafe(32), token_revoked_at=None, hold_reason=None)
    elif action in {"reopen", "return_to_draft"}: payload.update(public_token=None, token_revoked_at=_now() if action == "reopen" else card.get("token_revoked_at"), revision=(int(card.get("revision") or 1) + 1 if action == "reopen" else card.get("revision", 1)))
    updated = _rows(supabase_admin.table("report_cards").update(payload).eq("id", card["id"]).eq("school_id", _sid(user)).eq("status", old).execute())
    if not updated: _fail(409, "concurrent_transition: This report card has already moved to another stage. Refresh the page.")
    row = updated[0]
    if action == "approve_class":
        _event(user, row, "submitted", "reviewed", "review", reason)
        _event(user, row, "reviewed", "approved", "approve", reason)
        for stage in ("review", "approve"):
            await log_activity(
                action=f"report_cards.{stage}", school_id=_sid(user),
                user_id=str(user.user_id), entity_type="report_card", entity_id=row["id"],
                metadata={"student_id": student_id, "term_id": term_id,
                          "from": "submitted" if stage == "review" else "reviewed",
                          "to": "reviewed" if stage == "review" else "approved"},
            )
    else:
        _event(user, row, old, new, action, event_reason)
        await log_activity(action=f"report_cards.{action}", school_id=_sid(user), user_id=str(user.user_id), entity_type="report_card", entity_id=row["id"], metadata={"student_id": student_id, "term_id": term_id, "from": old, "to": new, "notice": fee_notice if action == "release" else None})
    if action == "release":
        # The notice is returned to callers and recorded in the event history;
        # it is not a database column on report_cards.
        return {**row, "outcome": "released", "fee_status_notice": fee_notice, "reason": fee_notice}
    return row

FLOW = [
    ("draft", "Draft"), ("submitted", "Submitted"), ("reviewed", "Reviewed"),
    ("approved", "Approved"), ("released", "Released"),
]


def _positions_on(school_id, class_id=None):
    """The one positions rule: class override, else the school default."""
    return effective_show_position(school_id, class_id, client=supabase_admin)


def _missing_text(students):
    return "; ".join(
        f"{s.get('full_name') or s['student_id']}: " + ", ".join(
            f"{m.get('subject')} — {m.get('component')}" for m in (s.get("missing") or [])
        )
        for s in students
    )


def _staff_scope(user, term_id, class_id, arm):
    """Return (is_admin, is_class_teacher) for this class/arm/session."""
    if user.role == "school_admin":
        return True, False
    if user.role != "teacher":
        return False, False
    school_id = _sid(user)
    term = _rows(supabase_admin.table("terms").select("session_id")
                 .eq("school_id", school_id).eq("id", term_id).limit(1).execute())
    if not term:
        return False, False
    rows = _rows(supabase_admin.table("class_teacher_assignments").select("id")
                 .eq("school_id", school_id).eq("user_id", str(user.user_id))
                 .eq("class_id", class_id).eq("session_id", term[0]["session_id"])
                 .eq("is_active", True).execute())
    is_ct = any((r.get("arm") or None) == (arm or None) or not r.get("arm") for r in rows)
    return False, is_ct


def _next_action(rows, is_admin, is_class_teacher, writable, hold_enabled):
    """Compute the single class-level action from server-side state only."""
    if not writable or not (is_admin or is_class_teacher):
        return None

    def skipped_for(eligible_ids, stage, reason):
        skipped = []
        for row in rows:
            if str(row["student_id"]) in eligible_ids:
                continue
            why = reason
            if stage == "approved" and row.get("hold_reason"):
                why = row["hold_reason"]
            elif stage == "draft" and not row.get("complete"):
                missing = ", ".join(f"{m.get('subject')} — {m.get('component')}"
                                    for m in (row.get("missing") or []))
                why = f"Incomplete scores: {missing}." if missing else "Incomplete scores."
            skipped.append({
                "student_id": row["student_id"], "full_name": row.get("full_name"),
                "reason": why,
            })
        return skipped

    if is_admin:
        stages = [
            ("release", "approved", "Release approved cards", "Not in Approved.",
             "students are approved and ready to be released."),
            ("approve_class", "submitted", "Approve class", "Not in Submitted.",
             "students are submitted and waiting for admin approval."),
            ("approve", "reviewed", "Approve class", "Not in Reviewed.",
             "students are reviewed and waiting for admin approval."),
        ]
        for action, stage, label, reason, suffix in stages:
            eligible = [r for r in rows if r["status"] == stage and not r.get("hold_reason")]
            if not eligible:
                continue
            ids = {str(r["student_id"]) for r in eligible}
            skipped = skipped_for(ids, stage, reason)
            notes = []
            if action == "release":
                notes = [{
                    "student_id": r["student_id"], "full_name": r.get("full_name"),
                    "reason": "No invoice for this term, fee status unknown",
                } for r in eligible if r.get("no_invoice")]
            return {
                "action": action, "label": label,
                "student_ids": [r["student_id"] for r in eligible],
                "count": len(eligible), "skipped_count": len(skipped), "skipped": skipped,
                "notes": notes,
                "message": f"{len(eligible)} {suffix}",
            }
        return None

    # Class teacher: submit complete draft cards; incomplete ones are skipped.
    eligible = [r for r in rows if r["status"] == "draft" and r.get("complete")]
    if not eligible:
        return None
    ids = {str(r["student_id"]) for r in eligible}
    skipped = skipped_for(ids, "draft", "Not in Draft.")
    return {
        "action": "submit", "label": "Submit class",
        "student_ids": [r["student_id"] for r in eligible],
        "count": len(eligible), "skipped_count": len(skipped), "skipped": skipped,
        "message": f"{len(eligible)} students have complete scores and are ready to be submitted.",
    }


async def status_for_arm(user, term_id, class_id, arm=None):
    """Server-driven workflow state, allowed actions and the class next step."""
    access = await _access(user, False)
    school_id = _sid(user)
    writable = bool(access.get("can_write"))

    # Start from the roster so students without a card still count as Draft.
    result = await results.get_results(user, term_id, class_id, arm)
    roster = {str(s["student_id"]): s for s in result.get("students", [])}

    cards = _rows(supabase_admin.table("report_cards").select("*")
                  .eq("school_id", school_id).eq("term_id", term_id)
                  .eq("class_id", class_id).execute())
    card_by_student = {}
    for card in cards:
        card_arm = card.get("arm") or None
        if arm is not None and card_arm is not None and str(card_arm) != str(arm):
            continue
        card_by_student[str(card["student_id"])] = card

    settings = _rows(supabase_admin.table("report_settings")
                     .select("hold_until_fees_cleared").eq("school_id", school_id).limit(1).execute())
    hold_enabled = bool(settings and settings[0].get("hold_until_fees_cleared"))

    is_admin, is_class_teacher = _staff_scope(user, term_id, class_id, arm)

    rows = []
    for student_id, student in roster.items():
        card = card_by_student.get(student_id)
        status = card.get("status", "draft") if card else "draft"
        hold_reason = card.get("hold_reason") if card else None
        actions = []
        if writable:
            if is_admin:
                if status == "submitted": actions = ["approve_class", "return_to_draft"]
                elif status == "reviewed": actions = ["approve", "return_to_draft"]
                elif status in {"approved", "released"}: actions = ["reopen"]
            elif is_class_teacher and status == "draft" and student.get("complete"):
                actions = ["submit"]
        no_invoice = bool(
            hold_enabled and status == "approved" and not hold_reason
            and not _fee_status(user, student_id, term_id)["has_invoice"]
        )
        rows.append({
            "student_id": student_id,
            "full_name": student.get("full_name"),
            "status": status,
            "revision": card.get("revision", 1) if card else 1,
            "hold_reason": hold_reason,
            "no_invoice": no_invoice,
            "complete": bool(student.get("complete")),
            "missing": student.get("missing", []),
            "allowed_actions": actions,
            "public_token": card.get("public_token") if status == "released" else None,
        })

    counts = {stage: 0 for stage, _ in FLOW}
    counts["held"] = 0
    for row in rows:
        if row["hold_reason"]:
            counts["held"] += 1
        else:
            counts[row["status"]] = counts.get(row["status"], 0) + 1

    current_stage = next(
        (stage for stage, _ in reversed(FLOW) if counts.get(stage, 0) > 0), "draft"
    )
    positions_on = _positions_on(school_id, str(class_id))
    settings = result.get("settings") or {}
    default_scales = _rows(
        supabase_admin.table("grade_scales").select("name")
        .eq("school_id", school_id).eq("is_default", True).limit(1).execute()
    )
    settings_in_effect = {
        "template_key": settings.get("template_key") or "classic",
        "show_position": positions_on,
        "decimals": int(settings.get("decimals") or 0),
        "hold_until_fees_cleared": hold_enabled,
        "grade_scale_name": (default_scales[0].get("name") if default_scales else None)
            or DEFAULT_SCALE_NAME,
    }
    next_action = _next_action(rows, is_admin, is_class_teacher, writable, hold_enabled)
    blocked = None
    if writable and positions_on and next_action:
        if next_action["action"] == "submit" and any(not r["complete"] for r in rows):
            incomplete = [r for r in rows if not r["complete"]]
            blocked = ("Submit class needs every student in the arm to be complete. Missing scores: "
                       + _missing_text(incomplete) + ".")
        elif next_action["action"] in ("approve", "approve_class"):
            in_progress = [r for r in rows if r["status"] == "draft"]
            if in_progress:
                blocked = ("This action is blocked until every student has been submitted. "
                           "Still in progress: "
                           + ", ".join(str(r.get("full_name") or r["student_id"]) for r in in_progress) + ".")
        elif next_action["action"] == "release":
            not_approved = [r for r in rows if r["status"] not in {"approved", "released"}]
            if not_approved:
                blocked = ("Release approved cards needs every student in the arm to be approved first. "
                           "Not approved: "
                           + ", ".join(str(r.get("full_name") or r["student_id"]) for r in not_approved) + ".")
    if blocked:
        next_action = None
    return {
        "students": rows,
        "counts": counts,
        "flow": [{"status": stage, "label": label, "count": counts.get(stage, 0)}
                 for stage, label in FLOW],
        "current_stage": current_stage,
        "next_action": next_action,
        "positions_on": positions_on,
        "blocked_message": blocked,
        "hold_until_fees_cleared": hold_enabled,
        "settings_in_effect": settings_in_effect,
        "message": (next_action["message"] if next_action
                    else blocked or "There is no further step for this class right now."),
    }

async def public_card(token):
    rows = _rows(supabase_admin.table("report_cards").select("id,school_id,student_id,term_id,released_at,public_token,status,token_revoked_at,current_snapshot_id").eq("public_token", token).eq("status", "released").is_("token_revoked_at", "null").limit(1).execute())
    if not rows: _fail(404, "report_card_not_available: This report card link is invalid or has been revoked.")
    card = rows[0]; snaps = _rows(supabase_admin.table("report_card_snapshots").select("snapshot").eq("id", card["current_snapshot_id"]).eq("school_id", card["school_id"]).limit(1).execute())
    if not snaps: _fail(404, "report_card_not_available: This report card link is invalid or has been revoked.")
    snap = snaps[0]["snapshot"]
    return card, snap

def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()[:10]


async def revoke_link(user: CurrentUser, term_id: str, student_id: str) -> dict:
    await _access(user, True)
    if user.role != "school_admin": _fail(403, "school_admin_required: Only a school administrator can perform this action.")
    card = _get_card(_sid(user), student_id, term_id)
    if not card or card.get("status") != "released": _fail(409, "released_card_required: Only a released report card can have a parent link.")
    payload = {"public_token": None, "token_revoked_at": _now(), "updated_at": _now()}
    rows = _rows(supabase_admin.table("report_cards").update(payload).eq("id", card["id"]).eq("school_id", _sid(user)).eq("status", "released").execute())
    if not rows: _fail(409, "concurrent_transition: This report card has already moved to another stage. Refresh the page.")
    row = rows[0]; _event(user, row, "released", "released", "revoke_link")
    await log_activity(action="report_cards.revoke_link", school_id=_sid(user), user_id=str(user.user_id), entity_type="report_card", entity_id=row["id"])
    return row


async def regenerate_link(user: CurrentUser, term_id: str, student_id: str) -> dict:
    await _access(user, True)
    if user.role != "school_admin": _fail(403, "school_admin_required: Only a school administrator can perform this action.")
    card = _get_card(_sid(user), student_id, term_id)
    if not card or card.get("status") != "released": _fail(409, "released_card_required: Only a released report card can have a parent link.")
    payload = {"public_token": secrets.token_urlsafe(32), "token_revoked_at": None, "updated_at": _now()}
    rows = _rows(supabase_admin.table("report_cards").update(payload).eq("id", card["id"]).eq("school_id", _sid(user)).eq("status", "released").execute())
    if not rows: _fail(409, "concurrent_transition: This report card has already moved to another stage. Refresh the page.")
    row = rows[0]; _event(user, row, "released", "released", "regenerate_link")
    await log_activity(action="report_cards.regenerate_link", school_id=_sid(user), user_id=str(user.user_id), entity_type="report_card", entity_id=row["id"])
    return row


async def recheck_holds(user: CurrentUser, term_id: str, class_id: str, arm: Optional[str] = None) -> list[dict]:
    await _access(user, True)
    if user.role != "school_admin": _fail(403, "school_admin_required: Only a school administrator can perform this action.")
    rows = _rows(supabase_admin.table("report_cards").select("student_id,arm,hold_reason").eq("school_id", _sid(user)).eq("term_id", term_id).eq("class_id", class_id).eq("status", "approved").execute())
    outcomes = []
    for row in rows:
        if arm is not None and (row.get("arm") or None) != arm: continue
        if not row.get("hold_reason"): continue
        try: outcomes.append({"student_id": row["student_id"], "outcome": (await transition(user, "release", term_id, row["student_id"])).get("status")})
        except HTTPException as exc: outcomes.append({"student_id": row["student_id"], "outcome": "held", "reason": exc.detail})
    return outcomes


async def bulk_transition(user: CurrentUser, action: str, term_id: str, student_ids: list[str]) -> list[dict]:
    """Return one outcome per student; a failure never aborts the whole batch."""
    outcomes = []
    for student_id in student_ids:
        try:
            row = await transition(user, action, term_id, student_id)
            outcome = row.get("outcome")
            if not outcome:
                outcome = "released" if row.get("status") == "released" else "done"
            notice = row.get("fee_status_notice")
            reason = row.get("reason") or row.get("hold_reason") or notice
            outcomes.append({
                "student_id": student_id,
                "outcome": outcome,
                "reason": reason,
                "notice": notice,
                "status": row.get("status"),
            })
        except HTTPException as exc:
            outcomes.append({
                "student_id": student_id,
                "outcome": "held" if "hold" in str(exc.detail) else "error",
                "reason": exc.detail,
                "notice": None,
            })
        except Exception:
            logger.exception("Report card bulk %s failed for one student", action)
            outcomes.append({
                "student_id": student_id, "outcome": "error",
                "reason": "This report card could not be updated. Please try again.",
                "notice": None,
            })
    return outcomes

async def ensure_unlocked(school_id: str, term_id: str, student_ids: list[str], client=None) -> None:
    if not student_ids:
        return
    db = client or supabase_admin
    try:
        rows = _rows(db.table('report_cards').select('student_id,status').eq('school_id', school_id).eq('term_id', term_id).execute())
    except (KeyError, AttributeError):
        return
    wanted = {str(value) for value in student_ids}
    if any(str(row.get('student_id')) in wanted and row.get('status') in LOCKED for row in rows):
        _fail(409, "report_card_locked: Scores and remarks cannot be edited after a report card has been submitted.")
