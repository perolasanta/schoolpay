# app/services/report_calc_service.py
#
# Report-card calculation. Pure functions take plain data and never
# query the DB; load_arm_data() is the thin DB layer. Nothing is
# snapshotted or stored: results always reflect current scores/scale.
# No grade decisions beyond band lookup, no release workflow.

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from app.core.database import supabase_admin
from app.services.grade_scale_service import default_bands_for_school, grade_for
from app.services.report_position_service import effective_show_position, school_default_show_position


def _decimal(value: Any) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def round_half_up(value: Any, decimals: int = 1) -> Decimal:
    """Display-only rounding with Decimal ROUND_HALF_UP."""
    number = _decimal(value) or Decimal(0)
    places = Decimal(1).scaleb(-max(0, min(2, int(decimals))))
    return number.quantize(places, rounding=ROUND_HALF_UP)


def display_number(value: Any, decimals: int = 1, trim_zeroes: bool = False) -> str:
    rounded = round_half_up(value, decimals)
    text = format(rounded, "f")
    if trim_zeroes:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _positions(values: dict[str, Decimal]) -> dict[str, int]:
    """Competition ranking: ties share a position; the next position skips."""
    ordered = sorted(values.items(), key=lambda item: (-item[1], item[0]))
    result = {}
    for student_id, value in ordered:
        result[student_id] = 1 + sum(1 for other in values.values() if other > value)
    return result


def compute_arm_results(data: dict[str, Any]) -> dict[str, Any]:
    """
    Pure calculation for one class arm/session/term.

    A missing active component score is never zero: the affected subject
    has no percent/grade, the student is listed as incomplete and is
    excluded from overall positions, but their entered scores still show.
    """
    decimals = int(data.get("decimals") or 0)
    show_position = (
        bool(data["show_position"]) if "show_position" in data
        else school_default_show_position(data.get("settings"))
    )
    bands = list(data.get("bands") or [])
    students = list(data.get("students") or [])
    subjects = list(data.get("subjects") or [])
    scores = list(data.get("scores") or [])

    score_index: dict[tuple[str, str, str], Decimal] = {}
    for row in scores:
        value = _decimal(row.get("score"))
        if value is not None:
            score_index[(str(row.get("student_id")), str(row.get("subject_id")), str(row.get("component_id")))] = value

    student_rows = []
    subject_stats: dict[str, dict[str, Any]] = {}
    incomplete_rows = []
    complete_student_ids: list[str] = []
    overall_totals: dict[str, Decimal] = {}
    overall_percents: dict[str, Decimal] = {}

    for student in students:
        student_id = str(student["id"])
        subject_results = []
        missing_all: list[dict] = []
        overall_total = Decimal(0)
        is_complete = True
        subject_total_by_student: dict[str, Decimal] = {}
        subject_percent_by_student: dict[str, Decimal] = {}

        for subject in subjects:
            subject_id = str(subject["id"])
            components = list(subject.get("components") or [])
            component_results = []
            subject_total = Decimal(0)
            max_total = sum(
                (_decimal(component.get("max_score")) or Decimal(0)) for component in components
            )
            missing: list[dict] = []

            for component in components:
                component_id = str(component["id"])
                value = score_index.get((student_id, subject_id, component_id))
                if value is None:
                    missing.append({
                        "subject": subject.get("name"),
                        "subject_id": subject_id,
                        "component": component.get("name"),
                        "component_id": component_id,
                    })
                    component_results.append({
                        "component_id": component_id,
                        "name": component.get("name"),
                        "max_score": str(round_half_up(component.get("max_score"), decimals)),
                        "score": None,
                    })
                else:
                    subject_total += value
                    component_results.append({
                        "component_id": component_id,
                        "name": component.get("name"),
                        "max_score": str(round_half_up(component.get("max_score"), decimals)),
                        "score": str(round_half_up(value, decimals)),
                    })

            percent = (subject_total / max_total * 100) if max_total > 0 and not missing else None
            grade_band = grade_for(bands, percent) if percent is not None else None
            subject_result = {
                "subject_id": subject_id,
                "name": subject.get("name"),
                "components": component_results,
                "total": display_number(subject_total, decimals, trim_zeroes=True),
                "percent": display_number(percent, decimals) if percent is not None else None,
                "grade": grade_band["grade"] if grade_band else None,
                "descriptor": grade_band.get("descriptor") if grade_band else None,
                "position": None,
                "incomplete": bool(missing),
                "missing": missing,
            }
            subject_results.append(subject_result)
            missing_all.extend(missing)
            if missing:
                is_complete = False
            else:
                subject_total_by_student[subject_id] = subject_total
                if percent is not None:
                    subject_percent_by_student[subject_id] = percent
            overall_total += subject_total
            stats = subject_stats.setdefault(subject_id, {"totals": {}, "percents": {}})
            if subject_id in subject_total_by_student:
                stats["totals"][student_id] = subject_total_by_student[subject_id]
                if subject_id in subject_percent_by_student:
                    stats["percents"][student_id] = subject_percent_by_student[subject_id]

        average_percent = None
        if is_complete and subjects:
            average_percent = sum(subject_percent_by_student.values()) / Decimal(len(subjects))
            complete_student_ids.append(student_id)
            overall_totals[student_id] = overall_total
            overall_percents[student_id] = average_percent

        student_rows.append({
            "student_id": student_id,
            "full_name": student.get("full_name"),
            "admission_number": student.get("admission_number"),
            "subjects": subject_results,
            "total": display_number(overall_total, decimals, trim_zeroes=True),
            "average_percent": (
                display_number(average_percent, decimals) if average_percent is not None else None
            ),
            "position": None,
            "number_in_class": len(students),
            "complete": is_complete,
            "missing": missing_all,
        })

        if missing_all:
            incomplete_rows.append({
                "student_id": student_id,
                "full_name": student.get("full_name"),
                "admission_number": student.get("admission_number"),
                "missing": missing_all,
            })

    subject_positions = {
        subject_id: _positions(stats["totals"])
        for subject_id, stats in subject_stats.items()
    }
    for row in student_rows:
        for subject_result in row["subjects"]:
            student_id = row["student_id"]
            subject_result["position"] = subject_positions.get(
                subject_result["subject_id"], {}
            ).get(student_id)

    overall_positions = _positions(overall_totals)
    for row in student_rows:
        if row["student_id"] in overall_positions:
            row["position"] = overall_positions[row["student_id"]]

    subject_summaries = []
    for subject in subjects:
        subject_id = str(subject["id"])
        totals = subject_stats.get(subject_id, {}).get("totals", {})
        percents = subject_stats.get(subject_id, {}).get("percents", {})
        subject_summaries.append({
            "subject_id": subject_id,
            "name": subject.get("name"),
            "class_average": display_number(
                sum(percents.values()) / Decimal(len(percents)), decimals
            ) if percents else None,
            "highest": display_number(max(totals.values()), decimals) if totals else None,
            "lowest": display_number(min(totals.values()), decimals) if totals else None,
            "positions": subject_positions.get(subject_id, {}),
        })

    if not show_position:
        # A school that hides positions must not store them in any snapshot.
        overall_positions = {}
        for row in student_rows:
            row["position"] = None
            for subject_result in row["subjects"]:
                subject_result["position"] = None
        for subject in subject_summaries:
            subject["positions"] = {}

    return {
        "students": student_rows,
        "subjects": subject_summaries,
        "incomplete": incomplete_rows,
        "complete_count": len(complete_student_ids),
        "number_in_class": len(students),
        "bands": bands,
        "decimals": decimals,
        "show_position": show_position,
    }


# ── Thin DB layer ────────────────────────────────────────────

def _rows(result: Any) -> list[dict]:
    return list(getattr(result, "data", None) or [])


def _select(table: str, school_id: str, **filters: Any) -> list[dict]:
    query = supabase_admin.table(table).select("*").eq("school_id", school_id)
    for column, value in filters.items():
        if value is not None:
            query = query.eq(column, value)
    return _rows(query.execute())


def load_arm_data(
    school_id: str,
    class_id: str,
    arm: Optional[str],
    term_id: str,
    session_id: Optional[str] = None,
) -> dict[str, Any]:
    """Load only what the pure calculation needs, all school-scoped."""
    school_id = str(school_id)
    terms = _select("terms", school_id, id=term_id)
    if not terms:
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="term_not_found: The selected term was not found.")
    term = terms[0]
    session_id = str(session_id or term["session_id"])

    enrollments = _select(
        "student_enrollments", school_id, class_id=class_id,
        session_id=session_id, is_active=True,
    )
    enrolled = [
        row for row in enrollments
        if (row.get("arm") or None) == (arm or None)
    ]
    student_ids = {str(row["student_id"]) for row in enrolled}
    student_rows = [
        row for row in _select("students", school_id)
        if str(row["id"]) in student_ids and row.get("status") == "active"
    ]
    students = [{
        "id": str(row["id"]),
        "full_name": " ".join(filter(None, [row.get("first_name"), row.get("last_name")])) or None,
        "admission_number": row.get("admission_number"),
    } for row in student_rows]

    mapping = _select("class_subjects", school_id, class_id=class_id, is_active=True)
    mapped_subject_ids = {
        str(row["subject_id"]) for row in mapping
        if (row.get("arm") or None) == (arm or None) or not row.get("arm")
    }
    subjects = []
    for row in _select("subjects", school_id, is_active=True):
        if str(row["id"]) not in mapped_subject_ids:
            continue
        components = [
            {
                "id": str(component["id"]),
                "name": component.get("name"),
                "max_score": str(component.get("max_score")),
            }
            for component in _select("assessment_components", school_id, is_active=True)
        ]
        subjects.append({
            "id": str(row["id"]), "name": row.get("name"), "components": components
        })
    subjects.sort(key=lambda subject: str(subject.get("name") or "").lower())

    scores = [
        {
            "student_id": str(row["student_id"]),
            "subject_id": str(row["subject_id"]),
            "component_id": str(row["component_id"]),
            "score": row.get("score"),
        }
        for row in _select("scores", school_id, term_id=term_id)
        if str(row["student_id"]) in student_ids
    ]

    settings_rows = _select("report_settings", school_id)
    settings = settings_rows[0] if settings_rows else {}
    # One effective value for calculation, results, PDF, snapshot and workflow.
    positions_on = effective_show_position(school_id, class_id, client=supabase_admin)
    settings["show_position"] = positions_on
    schools = _rows(
        supabase_admin.table("schools").select("*").eq("id", school_id).limit(1).execute()
    )
    school = schools[0] if schools else {}
    sessions = _select("academic_sessions", school_id, id=session_id)
    classes = _select("classes", school_id, id=class_id)

    return {
        "students": students,
        "subjects": subjects,
        "scores": scores,
        "bands": default_bands_for_school(school_id),
        "decimals": int(settings.get("decimals") or 1),
        "show_position": positions_on,
        "show_class_average": bool(settings.get("show_class_average", True)),
        "settings": settings,
        "school": school,
        "term": {"id": str(term["id"]), "name": term.get("name")},
        "session": {"id": session_id, "name": sessions[0].get("name") if sessions else None},
        "class": {"id": str(class_id), "name": classes[0].get("name") if classes else None},
        "arm": arm,
    }
