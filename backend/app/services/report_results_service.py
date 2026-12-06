# app/services/report_results_service.py
#
# School-scoped access control and data loading for report settings,
# remarks, calculated results and preview PDF cards.

from typing import Any, Optional

from fastapi import HTTPException, status

from app.core.database import supabase_admin
from app.core.module_guard import require_module
from app.core.security import CurrentUser
from app.services import report_calc_service as calc
from app.services.activity_service import log_activity
from app.utils.report_templates import build_card

MODULE_KEY = "report_cards"


def _rows(result: Any) -> list[dict]:
    return list(getattr(result, "data", None) or [])


def _select(table: str, school_id: str, **filters: Any) -> list[dict]:
    query = supabase_admin.table(table).select("*").eq("school_id", school_id)
    for column, value in filters.items():
        if value is not None:
            query = query.eq(column, value)
    return _rows(query.execute())


def _fail(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


async def _report_access(user: CurrentUser, write: bool = False) -> dict:
    access = await require_module(MODULE_KEY, write=write)(user)
    if not write and access.get("state") in {"trial_expired", "suspended"}:
        raise _fail(status.HTTP_403_FORBIDDEN, "module_locked: Report-card previews are unavailable until the module is unlocked.")
    return access


async def get_settings(user: CurrentUser) -> dict:
    await _report_access(user)
    rows = _select("report_settings", str(user.school_id))
    if rows:
        return rows[0]
    return {
        "template_key": "classic", "school_motto": None, "headteacher_name": None,
        "show_position": True, "show_class_average": True, "decimals": 1,
        "next_term_begins": None, "accent_color": "#D4A843", "hold_until_fees_cleared": False,
    }


async def upsert_settings(user: CurrentUser, data: dict) -> dict:
    access = await require_module(MODULE_KEY, write=True)(user)
    if not access["can_write"]:
        raise _fail(status.HTTP_403_FORBIDDEN, "module_read_only: Report cards are read-only for your school. Contact SchoolPay to unlock them.")
    if user.role != "school_admin":
        raise _fail(status.HTTP_403_FORBIDDEN, "school_admin_required: Only a school administrator can change report settings.")
    payload = {"school_id": str(user.school_id)}
    for key in (
        "template_key", "school_motto", "headteacher_name", "show_position",
        "show_class_average", "decimals", "next_term_begins", "accent_color",
        "hold_until_fees_cleared",
    ):
        if key in data:
            payload[key] = data[key]
    rows = _rows(
        supabase_admin.table("report_settings")
        .upsert(payload, on_conflict="school_id").execute()
    )
    row = rows[0] if rows else payload
    await log_activity(
        action="report_cards.settings_updated",
        school_id=str(user.school_id), user_id=str(user.user_id),
        entity_type="report_settings", entity_id=str(row.get("id")),
        metadata={"fields": sorted(key for key in payload if key != "school_id")},
    )
    return row


def _term_session(school_id: str, term_id: str) -> dict:
    terms = _select("terms", school_id, id=term_id)
    if not terms:
        raise _fail(status.HTTP_404_NOT_FOUND, "term_not_found: The selected term was not found.")
    return terms[0]


def _enrollment_for_student(school_id: str, student_id: str, session_id: str) -> dict:
    rows = _select(
        "student_enrollments", school_id, student_id=student_id,
        session_id=session_id, is_active=True,
    )
    if not rows:
        raise _fail(status.HTTP_404_NOT_FOUND, "student_not_enrolled: The student is not enrolled for this term.")
    return rows[0]


async def _teacher_scope(
    user: CurrentUser, class_id: str, arm: Optional[str], session_id: str
) -> str:
    """Return 'class_teacher', 'subject_teacher' or raise 403."""
    if user.role == "school_admin":
        return "admin"
    if user.role != "teacher":
        raise _fail(status.HTTP_403_FORBIDDEN, "Access denied: report cards are not available to this role.")
    school_id = str(user.school_id)
    class_assignments = _select(
        "class_teacher_assignments", school_id, user_id=str(user.user_id),
        class_id=str(class_id), session_id=str(session_id), is_active=True,
    )
    if any((row.get("arm") or None) == (arm or None) or not row.get("arm") for row in class_assignments):
        return "class_teacher"
    subject_assignments = _select(
        "subject_teacher_assignments", school_id, user_id=str(user.user_id),
        class_id=str(class_id), session_id=str(session_id), is_active=True,
    )
    if any((row.get("arm") or None) == (arm or None) or not row.get("arm") for row in subject_assignments):
        return "subject_teacher"
    raise _fail(
        status.HTTP_403_FORBIDDEN,
        "teacher_not_assigned: You are not assigned to this class/arm/session.",
    )


async def get_remarks(user: CurrentUser, term_id: str, student_id: str) -> dict:
    await _report_access(user)
    school_id = str(user.school_id)
    term = _term_session(school_id, term_id)
    enrollment = _enrollment_for_student(school_id, student_id, str(term["session_id"]))
    scope = await _teacher_scope(
        user, str(enrollment["class_id"]), enrollment.get("arm"), str(term["session_id"])
    )
    if scope == "subject_teacher":
        raise _fail(status.HTTP_403_FORBIDDEN, "class_teacher_only: Only the class teacher may open remarks.")
    rows = _select("student_remarks", school_id, student_id=student_id, term_id=term_id)
    return rows[0] if rows else {
        "student_id": student_id, "term_id": term_id,
        "class_teacher_remark": "", "principal_remark": "",
    }


async def put_remark(user: CurrentUser, term_id: str, student_id: str, data: dict) -> dict:
    await require_module(MODULE_KEY, write=True)(user)
    school_id = str(user.school_id)
    term = _term_session(school_id, term_id)
    enrollment = _enrollment_for_student(school_id, student_id, str(term["session_id"]))
    scope = await _teacher_scope(
        user, str(enrollment["class_id"]), enrollment.get("arm"), str(term["session_id"])
    )
    if scope == "subject_teacher":
        raise _fail(status.HTTP_403_FORBIDDEN, "class_teacher_only: Only the class teacher may write remarks.")
    if user.role == "teacher" and "principal_remark" in data:
        raise _fail(status.HTTP_403_FORBIDDEN, "principal_remark_admin_only: Only a school administrator can edit the principal remark.")

    # Remark locking: school_admin may edit BOTH remark fields while a card is
    # Draft, Submitted or Reviewed (without returning it to Draft). Teachers
    # (class teachers) may edit only while Draft. Approved and Released cards
    # still require Reopen first. Scores remain locked from Submitted onward.
    card_rows = _rows(
        supabase_admin.table("report_cards")
        .select("id,status")
        .eq("school_id", school_id)
        .eq("student_id", student_id)
        .eq("term_id", term_id)
        .limit(1)
        .execute()
    )
    card = card_rows[0] if card_rows else None
    card_status = card.get("status", "draft") if card else "draft"
    if user.role == "school_admin":
        if card_status in {"approved", "released"}:
            raise _fail(
                status.HTTP_409_CONFLICT,
                "remark_edit_requires_reopen: This report card must be reopened before remarks can be edited. Ask the school admin to reopen it.",
            )
    else:
        if card_status != "draft":
            raise _fail(
                status.HTTP_409_CONFLICT,
                "remark_locked_after_submit: This report card has been submitted, so remarks can no longer be edited. Ask the school admin to return it to draft.",
            )

    payload = {"school_id": school_id, "student_id": student_id, "term_id": term_id}
    if "class_teacher_remark" in data:
        payload["class_teacher_remark"] = data["class_teacher_remark"]
    if "principal_remark" in data:
        payload["principal_remark"] = data["principal_remark"]
    payload["entered_by"] = str(user.user_id)
    rows = _rows(
        supabase_admin.table("student_remarks")
        .upsert(payload, on_conflict="student_id,term_id").execute()
    )
    await log_activity(
        action="report_cards.remark_saved", school_id=school_id,
        user_id=str(user.user_id), entity_type="student_remark",
        entity_id=str(rows[0].get("id")) if rows else None,
        metadata={"student_id": student_id, "term_id": term_id},
    )
    if card:
        supabase_admin.table("report_card_events").insert({
            "school_id": school_id, "report_card_id": card["id"], "student_id": student_id,
            "term_id": term_id, "from_status": card_status, "to_status": card_status,
            "action": "remark_edit", "actor_id": str(user.user_id), "actor_role": user.role,
            "reason": "remark_edit",
        }).execute()
    return rows[0] if rows else payload


async def get_results(
    user: CurrentUser, term_id: str, class_id: str, arm: Optional[str]
) -> dict:
    await _report_access(user)
    school_id = str(user.school_id)
    term = _term_session(school_id, term_id)
    scope = await _teacher_scope(user, class_id, arm, str(term["session_id"]))

    data = calc.load_arm_data(school_id, class_id, arm, term_id, str(term["session_id"]))
    if scope == "subject_teacher":
        assigned = {
            str(row["subject_id"]) for row in _select(
                "subject_teacher_assignments", school_id, user_id=str(user.user_id),
                class_id=class_id, session_id=str(term["session_id"]), is_active=True,
            ) if (row.get("arm") or None) == (arm or None) or not row.get("arm")
        }
        data["subjects"] = [row for row in data["subjects"] if row["id"] in assigned]

    result = calc.compute_arm_results(data)
    if scope == "subject_teacher":
        for student in result["students"]:
            student["position"] = None
            student["average_percent"] = None
            student["total"] = None
        result["incomplete"] = [
            item for item in result["incomplete"]
            if any(missing.get("subject_id") in {s["id"] for s in data["subjects"]}
                   for missing in item["missing"])
        ]

    remarks = {}
    for row in _select("student_remarks", school_id, term_id=term_id):
        remarks[str(row["student_id"])] = row
    result["remarks"] = remarks
    result["scope"] = scope
    result["school"] = data["school"]
    result["settings"] = data["settings"]
    result["term"] = data["term"]
    result["session"] = data["session"]
    result["class"] = data["class"]
    return result


async def get_pdf_cards(
    user: CurrentUser, term_id: str, class_id: Optional[str] = None,
    arm: Optional[str] = None, student_id: Optional[str] = None,
) -> tuple[list[dict], bool]:
    """Return template-ready cards and whether they must be watermarked."""
    access = await _report_access(user)
    school_id = str(user.school_id)
    if student_id and not class_id:
        term = _term_session(school_id, term_id)
        enrollment = _enrollment_for_student(school_id, student_id, str(term["session_id"]))
        class_id = str(enrollment["class_id"])
        arm = enrollment.get("arm")

    if not class_id:
        raise _fail(status.HTTP_400_BAD_REQUEST, "A class is required to load results.")

    result = await get_results(user, term_id, class_id, arm)
    students = result["students"]
    if student_id:
        students = [row for row in students if row["student_id"] == str(student_id)]
        if not students:
            raise _fail(status.HTTP_404_NOT_FOUND, "student_not_in_results: The student has no results for this term.")

    cards = []
    frozen_rows = _rows(
        supabase_admin.table("report_cards").select("student_id,status,current_snapshot_id")
        .eq("school_id", school_id).eq("term_id", term_id).eq("class_id", class_id).execute()
    )
    frozen_by_student = {
        str(row["student_id"]): row for row in frozen_rows
        if row.get("status") in {"approved", "released"} and row.get("current_snapshot_id")
    }
    for student in students:
        frozen = frozen_by_student.get(str(student["student_id"]))
        if frozen:
            snapshots = _rows(
                supabase_admin.table("report_card_snapshots").select("snapshot")
                .eq("school_id", school_id).eq("id", frozen["current_snapshot_id"]).limit(1).execute()
            )
            card = (snapshots[0].get("snapshot", {}).get("card") if snapshots else None)
            card = card or build_card(result, student["student_id"])
        else:
            card = build_card(result, student["student_id"])
        logo = (result.get("school") or {}).get("logo_url")
        card["logo_url"] = logo
        cards.append(card)
    return cards, bool(access["watermark"])
