# app/services/report_academic_service.py
#
# Academic configuration and score-entry operations for the
# report_cards module. This file deliberately contains NO calculation,
# grade scales, PDF rendering or approval workflow.
#
# Every function receives the CurrentUser from the JWT; school_id is
# always taken from that object, never from a request body. Reads and
# writes go through require_module("report_cards"), and writes require
# either school_admin or a matching subject_teacher_assignment.
#
# Bulk score upserts are all-or-nothing: every row is validated first,
# errors are returned per row, and rows are only written when none fail.

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from uuid import UUID

from fastapi import HTTPException, status

from app.core.database import supabase_admin
from app.core.module_guard import require_module
from app.core.security import CurrentUser
from app.services.activity_service import log_activity

MODULE_KEY = "report_cards"
CONFIG_TABLES = {
    "subjects",
    "class_subjects",
    "subject_teacher_assignments",
    "class_teacher_assignments",
    "assessment_components",
}


def _school_id(user: CurrentUser) -> str:
    return str(user.school_id)


def _fail(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


async def _check_module(user: CurrentUser, write: bool = False) -> dict:
    """Run the same module guard the report endpoints use."""
    return await require_module(MODULE_KEY, write=write)(user)


def _require_admin(user: CurrentUser) -> None:
    if user.role != "school_admin":
        raise _fail(
            status.HTTP_403_FORBIDDEN,
            "school_admin_required: Only a school administrator can change report card setup.",
        )


def _rows(result: Any) -> list[dict]:
    return list(getattr(result, "data", None) or [])


def _select(table: str, school_id: str, **filters: Any) -> list[dict]:
    query = supabase_admin.table(table).select("*").eq("school_id", school_id)
    for column, value in filters.items():
        if value is not None:
            query = query.eq(column, value)
    return _rows(query.execute())


def _get(table: str, school_id: str, record_id: str) -> dict:
    rows = _rows(
        supabase_admin.table(table)
        .select("*")
        .eq("school_id", school_id)
        .eq("id", record_id)
        .limit(1)
        .execute()
    )
    if not rows:
        raise _fail(status.HTTP_404_NOT_FOUND, f"{table}_not_found: The requested record was not found.")
    return rows[0]


def _insert(table: str, payload: dict) -> dict:
    rows = _rows(supabase_admin.table(table).insert(payload).execute())
    return rows[0] if rows else payload


def _update(table: str, school_id: str, record_id: str, payload: dict) -> dict:
    rows = _rows(
        supabase_admin.table(table)
        .update(payload)
        .eq("school_id", school_id)
        .eq("id", record_id)
        .execute()
    )
    if not rows:
        raise _fail(status.HTTP_404_NOT_FOUND, f"{table}_not_found: The requested record was not found.")
    return rows[0]


def _arm_matches(value: Optional[str], wanted: Optional[str]) -> bool:
    return (value or None) == (wanted or None)


def _decimal(value: Any) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


# ── Teacher assignment checks ───────────────────────────────

def _teacher_is_assigned(
    school_id: str,
    user_id: str,
    subject_id: str,
    class_id: str,
    arm: Optional[str],
    session_id: str,
) -> bool:
    assignments = _select(
        "subject_teacher_assignments",
        school_id,
        user_id=user_id,
        subject_id=subject_id,
        class_id=class_id,
        session_id=session_id,
        is_active=True,
    )
    # A NULL arm assignment covers the whole class (all arms).
    return any(_arm_matches(row.get("arm"), arm) or not row.get("arm") for row in assignments)


def _subject_has_any_teacher(
    school_id: str,
    subject_id: str,
    class_id: str,
    session_id: str,
    arm: Optional[str],
) -> bool:
    """True when at least one subject-teacher assignment covers this subject
    for the class/arm/session (a NULL arm covers every arm)."""
    rows = _rows(
        supabase_admin.table("subject_teacher_assignments")
        .select("id")
        .eq("school_id", school_id)
        .eq("subject_id", subject_id)
        .eq("class_id", class_id)
        .eq("session_id", session_id)
        .eq("is_active", True)
        .execute()
    )
    return any(_arm_matches(row.get("arm"), arm) or not row.get("arm") for row in rows)


def _teacher_is_class_teacher_of_arm(
    school_id: str,
    teacher_id: str,
    class_id: str,
    session_id: str,
    arm: Optional[str],
) -> bool:
    rows = _rows(
        supabase_admin.table("class_teacher_assignments")
        .select("id")
        .eq("school_id", school_id)
        .eq("user_id", teacher_id)
        .eq("class_id", class_id)
        .eq("session_id", session_id)
        .eq("is_active", True)
        .execute()
    )
    return any(_arm_matches(row.get("arm"), arm) or not row.get("arm") for row in rows)


async def _check_score_access(
    user: CurrentUser,
    subject_id: str,
    class_id: str,
    arm: Optional[str],
    session_id: str,
    write: bool,
) -> None:
    await _check_module(user, write=write)
    if user.role == "school_admin":
        return
    if user.role == "teacher":
        teacher_id = str(user.user_id)
        school_id = _school_id(user)
        # A subject-teacher assignment, when present, is the scorer.
        if _teacher_is_assigned(
            school_id, teacher_id, str(subject_id), str(class_id), arm, str(session_id)
        ):
            return
        # No subject teacher assigned for this subject/class/arm/session:
        # the class teacher of the arm is the default scorer. If a subject
        # teacher IS assigned (to someone else), the class teacher is locked out.
        if _subject_has_any_teacher(school_id, str(subject_id), str(class_id), str(session_id), arm):
            raise _fail(
                status.HTTP_403_FORBIDDEN,
                "teacher_not_assigned: This subject already has an assigned subject teacher.",
            )
        if _teacher_is_class_teacher_of_arm(school_id, teacher_id, str(class_id), str(session_id), arm):
            return
    raise _fail(
        status.HTTP_403_FORBIDDEN,
        "teacher_not_assigned: You are not assigned to score this subject for this class, arm and session.",
    )


# ── Subjects ────────────────────────────────────────────────

async def list_subjects(user: CurrentUser, active_only: bool = True) -> list[dict]:
    await _check_module(user)
    rows = _select("subjects", _school_id(user))
    if active_only:
        rows = [row for row in rows if row.get("is_active", True)]
    return sorted(rows, key=lambda row: (str(row.get("name") or "").lower()))


async def create_subject(user: CurrentUser, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    payload = {
        "school_id": _school_id(user),
        "name": str(data["name"]).strip(),
        "code": (data.get("code") or "").strip() or None,
        "is_active": bool(data.get("is_active", True)),
    }
    if not payload["name"]:
        raise _fail(status.HTTP_400_BAD_REQUEST, "Subject name is required.")
    row = _insert("subjects", payload)
    await log_activity(
        action="report_cards.subject_created",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type="subject",
        entity_id=str(row.get("id")),
        metadata={"name": payload["name"]},
    )
    return row


async def update_subject(user: CurrentUser, subject_id: str, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    payload = {key: value for key, value in data.items() if key in {"name", "code", "is_active"}}
    if not payload:
        raise _fail(status.HTTP_400_BAD_REQUEST, "No fields to update.")
    row = _update("subjects", _school_id(user), subject_id, payload)
    await log_activity(
        action="report_cards.subject_updated",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type="subject",
        entity_id=str(row.get("id")),
        metadata={"fields": sorted(payload)},
    )
    return row


async def deactivate_subject(user: CurrentUser, subject_id: str) -> dict:
    return await update_subject(user, subject_id, {"is_active": False})


# ── Class ↔ subject mapping ─────────────────────────────────

async def list_class_subjects(user: CurrentUser) -> list[dict]:
    await _check_module(user)
    return _select("class_subjects", _school_id(user))


async def create_class_subject(user: CurrentUser, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    payload = {
        "school_id": _school_id(user),
        "class_id": str(data["class_id"]),
        "arm": (data.get("arm") or "").strip().upper() or None,
        "subject_id": str(data["subject_id"]),
        "is_active": bool(data.get("is_active", True)),
    }
    row = _insert("class_subjects", payload)
    await log_activity(
        action="report_cards.class_subject_added",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type="class_subject",
        entity_id=str(row.get("id")),
        metadata={"class_id": payload["class_id"], "subject_id": payload["subject_id"]},
    )
    return row


async def update_class_subject(user: CurrentUser, record_id: str, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    payload = {key: value for key, value in data.items() if key in {"arm", "is_active"}}
    if not payload:
        raise _fail(status.HTTP_400_BAD_REQUEST, "No fields to update.")
    row = _update("class_subjects", _school_id(user), record_id, payload)
    await log_activity(
        action="report_cards.class_subject_updated",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type="class_subject",
        entity_id=str(row.get("id")),
        metadata={"fields": sorted(payload)},
    )
    return row


async def deactivate_class_subject(user: CurrentUser, record_id: str) -> dict:
    return await update_class_subject(user, record_id, {"is_active": False})


# ── Teacher assignments ─────────────────────────────────────

async def list_assignments(user: CurrentUser, kind: str) -> list[dict]:
    await _check_module(user)
    table = _assignment_table(kind)
    return _select(table, _school_id(user))


def _assignment_table(kind: str) -> str:
    if kind == "subject_teacher":
        return "subject_teacher_assignments"
    if kind == "class_teacher":
        return "class_teacher_assignments"
    raise _fail(status.HTTP_400_BAD_REQUEST, "Unknown assignment type.")


async def list_my_arms(user: CurrentUser, term_id: Optional[str] = None) -> list[dict]:
    """Class/arm options the caller may open (with the scope that grants them).

    Admins get every armed class for the term's session. Teachers get only
    their class-teacher arms and their subject-teacher arms, so the Remarks
    and Class Results pickers cannot offer a class/arm they cannot access.
    """
    await _check_module(user)
    if user.role not in ("teacher", "school_admin"):
        raise _fail(status.HTTP_403_FORBIDDEN, "Only teachers and admins have report-card arms.")
    school_id = _school_id(user)
    session_id: Optional[str] = None
    if term_id:
        terms = _select("terms", school_id, id=str(term_id))
        if not terms:
            raise _fail(status.HTTP_404_NOT_FOUND, "term_not_found: Term does not belong to this school.")
        session_id = str(terms[0]["session_id"])

    class_names = {str(row["id"]): row.get("name") for row in _select("classes", school_id)}
    arms: dict[tuple[str, Optional[str]], str] = {}

    if user.role == "school_admin":
        for enrollment in _select("student_enrollments", school_id, is_active=True):
            if session_id and str(enrollment.get("session_id")) != session_id:
                continue
            key = (str(enrollment["class_id"]), enrollment.get("arm") or None)
            arms[key] = "admin"
    else:
        for table, scope in (
            ("class_teacher_assignments", "class_teacher"),
            ("subject_teacher_assignments", "subject_teacher"),
        ):
            for row in _select(table, school_id, user_id=str(user.user_id), is_active=True):
                if session_id and str(row.get("session_id")) != session_id:
                    continue
                key = (str(row["class_id"]), row.get("arm") or None)
                if key not in arms or scope == "class_teacher":
                    arms[key] = scope

    return [
        {"class_id": class_id, "class_name": class_names.get(class_id), "arm": arm, "scope": scope}
        for (class_id, arm), scope in sorted(arms.items())
    ]


def _covers_arm(row_arm: Optional[str], wanted_arm: Optional[str]) -> bool:
    """A NULL arm covers every arm; a NULL wanted arm means whole class."""
    return (row_arm or None) is None or (wanted_arm or None) is None or str(row_arm) == str(wanted_arm)


async def list_my_assignments(user: CurrentUser, term_id: Optional[str] = None) -> dict:
    """All (class, arm, subject) combinations the caller may score for a term.

    A subject teacher may score their assigned subjects. A class teacher also
    scores every active class_subject of their arm that has NO subject-teacher
    assignment. A school_admin may score every active class_subject. Each item
    carries ``scorer`` = ``assigned`` | ``class_teacher_default`` | ``admin``.
    """
    await _check_module(user)
    if user.role not in ("teacher", "school_admin"):
        raise _fail(status.HTTP_403_FORBIDDEN, "Only teachers and admins have assignments.")

    school_id = _school_id(user)

    # Resolve the term's session so only relevant assignments are listed.
    session_id: Optional[str] = None
    if term_id:
        terms = _select("terms", school_id, id=str(term_id))
        if not terms:
            raise _fail(status.HTTP_404_NOT_FOUND, "term_not_found: Term does not belong to this school.")
        session_id = str(terms[0]["session_id"])

    def in_session(row: dict) -> bool:
        return session_id is None or str(row.get("session_id")) == session_id

    subject_rows = _select("subjects", school_id)
    subject_names = {str(row["id"]): row.get("name") for row in subject_rows}
    active_subject_ids = {str(row["id"]) for row in subject_rows if row.get("is_active", True)}
    class_names = {str(row["id"]): row.get("name") for row in _select("classes", school_id)}
    session_names = {
        str(row["id"]): row.get("name") for row in _select("academic_sessions", school_id)
    }

    my_subject = _select(
        "subject_teacher_assignments", school_id, user_id=str(user.user_id), is_active=True
    )
    my_class = _select(
        "class_teacher_assignments", school_id, user_id=str(user.user_id), is_active=True
    )
    class_subjects = _select("class_subjects", school_id, is_active=True)
    all_subject_teachers = _select("subject_teacher_assignments", school_id, is_active=True)

    def enrich(rows: list[dict]) -> list[dict]:
        return [
            {
                **row,
                "subject_name": subject_names.get(str(row.get("subject_id"))),
                "class_name": class_names.get(str(row.get("class_id"))),
                "session_name": session_names.get(str(row.get("session_id"))),
            }
            for row in rows
        ]

    def item(cs: dict, session: str, scorer: str) -> dict:
        subject_id = str(cs["subject_id"])
        return {
            "class_id": str(cs["class_id"]),
            "class_name": class_names.get(str(cs["class_id"])),
            "arm": cs.get("arm") or None,
            "subject_id": subject_id,
            "subject_name": subject_names.get(subject_id),
            "session_id": session,
            "session_name": session_names.get(session),
            "scorer": scorer,
        }

    scorable: list[dict] = []
    seen: set[tuple[str, Optional[str], str]] = set()

    def add(cs: dict, session: str, scorer: str) -> None:
        key = (str(cs["class_id"]), cs.get("arm") or None, str(cs["subject_id"]))
        if key in seen:
            return
        seen.add(key)
        scorable.append(item(cs, session, scorer))

    # (a) The user's own subject-teacher assignments (an assigned scorer).
    for sta in my_subject:
        if not in_session(sta):
            continue
        if str(sta.get("subject_id")) not in active_subject_ids:
            continue
        add({"class_id": sta["class_id"], "arm": sta.get("arm"), "subject_id": sta["subject_id"]},
            str(sta["session_id"]), "assigned")

    if user.role == "school_admin":
        # Admin may score every active class_subject for the term's session.
        for cs in class_subjects:
            if str(cs.get("subject_id")) not in active_subject_ids:
                continue
            add(cs, session_id or "", "admin")
    else:
        # (b) Class teacher of an arm scores active class_subjects of that
        # class/arm which have no subject-teacher assignment.
        for ct in my_class:
            if not in_session(ct):
                continue
            session = str(ct["session_id"])
            for cs in class_subjects:
                if str(cs.get("class_id")) != str(ct["class_id"]):
                    continue
                if not _covers_arm(ct.get("arm"), cs.get("arm")):
                    continue
                if str(cs.get("subject_id")) not in active_subject_ids:
                    continue
                covered = any(
                    str(sta.get("subject_id")) == str(cs["subject_id"])
                    and str(sta.get("class_id")) == str(cs["class_id"])
                    and str(sta.get("session_id")) == session
                    and _covers_arm(sta.get("arm"), cs.get("arm"))
                    for sta in all_subject_teachers
                )
                if covered:
                    continue
                add(cs, session, "class_teacher_default")

    return {
        "subject_teacher": enrich(my_subject),
        "class_teacher": enrich(my_class),
        "scorable": scorable,
    }


async def create_assignment(user: CurrentUser, kind: str, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    table = _assignment_table(kind)
    school_id = _school_id(user)
    payload = {
        "school_id": school_id,
        "class_id": str(data["class_id"]),
        "arm": (data.get("arm") or "").strip().upper() or None,
        "session_id": str(data["session_id"]),
        "user_id": str(data["user_id"]),
        "is_active": bool(data.get("is_active", True)),
    }
    if table == "subject_teacher_assignments":
        payload["subject_id"] = str(data["subject_id"])

        staff = _select("users", school_id, id=payload["user_id"])
        if not staff or staff[0].get("role") != "teacher":
            raise _fail(status.HTTP_400_BAD_REQUEST, "Subject teachers must have the teacher role.")
    try:
        row = _insert(table, payload)
    except Exception:
        raise _fail(status.HTTP_409_CONFLICT, "This assignment already exists.")

    await log_activity(
        action="report_cards.assignment_created",
        school_id=school_id,
        user_id=str(user.user_id),
        entity_type=table,
        entity_id=str(row.get("id")),
        metadata={"assignment_type": kind, "user_id": payload["user_id"]},
    )
    return row


async def update_assignment(user: CurrentUser, kind: str, record_id: str, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    table = _assignment_table(kind)
    allowed = {"arm", "session_id", "user_id", "is_active", "subject_id"}
    payload = {
        key: value for key, value in data.items()
        if key in allowed and (table == "subject_teacher_assignments" or key != "subject_id")
    }
    if not payload:
        raise _fail(status.HTTP_400_BAD_REQUEST, "No fields to update.")
    row = _update(table, _school_id(user), record_id, payload)
    await log_activity(
        action="report_cards.assignment_updated",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type=table,
        entity_id=str(row.get("id")),
        metadata={"assignment_type": kind, "fields": sorted(payload)},
    )
    return row


async def deactivate_assignment(user: CurrentUser, kind: str, record_id: str) -> dict:
    return await update_assignment(user, kind, record_id, {"is_active": False})


# ── Assessment components ───────────────────────────────────

async def list_components(user: CurrentUser, active_only: bool = True) -> list[dict]:
    await _check_module(user)
    rows = _select("assessment_components", _school_id(user))
    if active_only:
        rows = [row for row in rows if row.get("is_active", True)]
    return sorted(rows, key=lambda row: (int(row.get("sort_order") or 0), str(row.get("name"))))


async def create_component(user: CurrentUser, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    max_score = _decimal(data.get("max_score"))
    if max_score is None or max_score <= 0:
        raise _fail(status.HTTP_400_BAD_REQUEST, "The maximum score must be greater than zero.")
    payload = {
        "school_id": _school_id(user),
        "name": str(data["name"]).strip(),
        "max_score": str(max_score),
        "sort_order": int(data.get("sort_order") or 0),
        "is_active": bool(data.get("is_active", True)),
    }
    if not payload["name"]:
        raise _fail(status.HTTP_400_BAD_REQUEST, "Component name is required.")
    row = _insert("assessment_components", payload)
    await log_activity(
        action="report_cards.component_created",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type="assessment_component",
        entity_id=str(row.get("id")),
        metadata={"name": payload["name"]},
    )
    return row


async def update_component(user: CurrentUser, component_id: str, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    payload: dict[str, Any] = {}
    if "name" in data:
        payload["name"] = str(data["name"]).strip()
    if "sort_order" in data:
        payload["sort_order"] = int(data["sort_order"])
    if "is_active" in data:
        payload["is_active"] = bool(data["is_active"])
    if "max_score" in data:
        value = _decimal(data["max_score"])
        if value is None or value <= 0:
            raise _fail(status.HTTP_400_BAD_REQUEST, "The maximum score must be greater than zero.")
        payload["max_score"] = str(value)
    if not payload:
        raise _fail(status.HTTP_400_BAD_REQUEST, "No fields to update.")
    row = _update("assessment_components", _school_id(user), component_id, payload)
    await log_activity(
        action="report_cards.component_updated",
        school_id=_school_id(user),
        user_id=str(user.user_id),
        entity_type="assessment_component",
        entity_id=str(row.get("id")),
        metadata={"fields": sorted(payload)},
    )
    return row


async def deactivate_component(user: CurrentUser, component_id: str) -> dict:
    return await update_component(user, component_id, {"is_active": False})


def active_max_total(user: CurrentUser, components: list[dict]) -> Decimal:
    """Reportable total of active component max scores (not forced to 100)."""
    return sum((_decimal(row.get("max_score")) or Decimal(0) for row in components), Decimal(0))


# ── Score grid and bulk upsert ──────────────────────────────

def _context_valid(
    school_id: str,
    term_id: str,
    subject_id: str,
    class_id: str,
    arm: Optional[str],
) -> tuple[dict, list[dict]]:
    terms = _select("terms", school_id, id=term_id)
    if not terms:
        raise _fail(status.HTTP_404_NOT_FOUND, "term_not_found: Term does not belong to this school.")
    term = terms[0]

    subjects = _select("subjects", school_id, id=subject_id, is_active=True)
    if not subjects:
        raise _fail(status.HTTP_404_NOT_FOUND, "subject_not_found: The selected subject was not found or is inactive.")

    mapping = _select(
        "class_subjects", school_id, class_id=class_id, subject_id=subject_id, is_active=True
    )
    mapped = [row for row in mapping if _arm_matches(row.get("arm"), arm) or not row.get("arm")]
    if not mapped:
        raise _fail(
            status.HTTP_403_FORBIDDEN,
            "subject_not_offered: This subject is not mapped to the class/arm.",
        )
    return term, mapped


def _enrolled_students(
    school_id: str, session_id: str, class_id: str, arm: Optional[str]
) -> list[dict]:
    enrollments = _select(
        "student_enrollments",
        school_id,
        session_id=session_id,
        class_id=class_id,
        is_active=True,
    )
    enrolled = [
        row for row in enrollments
        if _arm_matches(row.get("arm"), arm) or (not row.get("arm") and not arm)
    ]
    student_ids = [row["student_id"] for row in enrolled]
    if not student_ids:
        return []
    students = {}
    wanted = {str(value) for value in student_ids}
    rows = _rows(
        supabase_admin.table("students")
        .select("id, admission_number, first_name, last_name")
        .eq("school_id", school_id)
        .execute()
    )
    students.update({
        str(row["id"]): row for row in rows if str(row["id"]) in wanted
    })
    return [
        {
            "student_id": row["student_id"],
            "admission_number": students.get(str(row["student_id"]), {}).get("admission_number"),
            "full_name": " ".join(
                filter(None, [
                    students.get(str(row["student_id"]), {}).get("first_name"),
                    students.get(str(row["student_id"]), {}).get("last_name"),
                ])
            ) or None,
        }
        for row in enrolled
    ]


async def get_score_grid(
    user: CurrentUser,
    class_id: str,
    arm: Optional[str],
    subject_id: str,
    term_id: str,
) -> dict:
    school_id = _school_id(user)
    term, _ = _context_valid(school_id, term_id, subject_id, class_id, arm)
    session_id = str(term["session_id"])
    await _check_score_access(user, subject_id, class_id, arm, session_id, write=False)

    students = _enrolled_students(school_id, session_id, class_id, arm)
    components = await list_components(user, active_only=True)
    component_ids = [str(row["id"]) for row in components]
    scores: dict[str, dict[str, Any]] = {}

    student_ids = [row["student_id"] for row in students]
    if student_ids and component_ids:
        rows = _rows(
            supabase_admin.table("scores")
            .select("*")
            .eq("school_id", school_id)
            .eq("term_id", term_id)
            .eq("subject_id", subject_id)
            .execute()
        )
        wanted = {str(value) for value in student_ids}
        for row in rows:
            key = str(row.get("student_id"))
            if key in wanted:
                scores.setdefault(key, {})[str(row.get("component_id"))] = row.get("score")

    return {
        "class_id": str(class_id),
        "arm": arm,
        "subject_id": str(subject_id),
        "term_id": str(term_id),
        "session_id": session_id,
        "students": students,
        "components": [
            {
                "id": str(row["id"]),
                "name": row.get("name"),
                "max_score": str(row.get("max_score")),
                "sort_order": row.get("sort_order", 0),
            }
            for row in components
        ],
        "scores": scores,
    }


async def bulk_upsert_scores(user: CurrentUser, data: dict) -> dict:
    """
    Validate every row first. If any row fails, nothing is written and
    all errors are returned. Otherwise all rows are written in one
    PostgREST upsert (one transaction).
    """
    school_id = _school_id(user)
    class_id = str(data["class_id"])
    arm = (data.get("arm") or "").strip().upper() or None
    subject_id = str(data["subject_id"])
    term_id = str(data["term_id"])
    rows_in = list(data.get("rows") or [])

    term, _ = _context_valid(school_id, term_id, subject_id, class_id, arm)
    session_id = str(term["session_id"])
    await _check_score_access(user, subject_id, class_id, arm, session_id, write=True)
    from app.services.report_workflow_service import ensure_unlocked
    await ensure_unlocked(school_id, term_id, [str(row.get("student_id")) for row in rows_in if row.get("student_id")], supabase_admin)

    components = {
        str(row["id"]): row
        for row in await list_components(user, active_only=True)
    }
    enrolled = {
        str(row["student_id"]) for row in _enrolled_students(school_id, session_id, class_id, arm)
    }

    errors: list[dict] = []
    valid: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for index, item in enumerate(rows_in):
        student_id = str(item.get("student_id") or "")
        component_id = str(item.get("component_id") or "")
        value = _decimal(item.get("score"))
        row_errors: list[dict] = []

        def add(field: str, message: str) -> None:
            row_errors.append({
                "row": index,
                "student_id": student_id,
                "component_id": component_id,
                "field": field,
                "message": message,
            })

        if student_id not in enrolled:
            add("student_id", "Student is not enrolled in this class/arm for the session.")
        component = components.get(component_id)
        if not component:
            add("component_id", "Assessment component not found or inactive.")
        if value is None:
            add("score", "Score must be a number.")
        elif value < 0:
            add("score", "Score cannot be negative.")
        elif component and value > (_decimal(component.get("max_score")) or Decimal(0)):
            add("score", f"Score exceeds the component maximum of {component.get('max_score')}.")

        key = (student_id, component_id)
        if key in seen:
            add("score", "Duplicate score cell in the submitted rows.")
        seen.add(key)

        if row_errors:
            errors.extend(row_errors)
            continue

        valid.append({
            "school_id": school_id,
            "student_id": student_id,
            "term_id": term_id,
            "subject_id": subject_id,
            "component_id": component_id,
            "score": str(value),
            "entered_by": str(user.user_id),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

    if errors:
        return {"saved": 0, "errors": errors}
    if not valid:
        return {"saved": 0, "errors": []}

    try:
        supabase_admin.table("scores").upsert(
            valid, on_conflict="student_id,term_id,subject_id,component_id"
        ).execute()
    except Exception as exc:
        return {
            "saved": 0,
            "errors": [{
                "row": None,
                "student_id": None,
                "component_id": None,
                "field": "database",
                "message": f"Scores were not saved: {exc}",
            }],
        }

    await log_activity(
        action="report_cards.scores_saved",
        school_id=school_id,
        user_id=str(user.user_id),
        entity_type="scores",
        metadata={
            "count": len(valid),
            "class_id": class_id,
            "arm": arm,
            "subject_id": subject_id,
            "term_id": term_id,
        },
    )
    return {"saved": len(valid), "errors": []}
