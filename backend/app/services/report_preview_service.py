"""School-admin summary and fictional sample-card rendering for report settings."""

import hashlib
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException, status

from app.core.database import supabase_admin
from app.core.security import CurrentUser
from app.services import grade_scale_service, report_position_service, report_results_service
from app.services.report_calc_service import compute_arm_results
from app.utils.pdf_assets import get_school_logo_bytes
from app.utils.report_pdf import render_report_pdf
from app.utils.report_templates import build_card

MODULE_KEY = "report_cards"
SAMPLE_STUDENT_ID = "00000000-0000-0000-0000-000000000001"
SAMPLE_MARKER = "SAMPLE - NOT A REAL REPORT CARD"
DEFAULT_SETTINGS = {
    "template_key": "classic",
    "school_motto": None,
    "headteacher_name": None,
    "show_position": True,
    "show_class_average": True,
    "decimals": 1,
    "next_term_begins": None,
    "accent_color": "#D4A843",
    "hold_until_fees_cleared": False,
}


def _rows(result: Any) -> list[dict]:
    return list(getattr(result, "data", None) or [])


def _select(table: str, school_id: str, **filters: Any) -> list[dict]:
    query = supabase_admin.table(table).select("*").eq("school_id", str(school_id))
    for column, value in filters.items():
        if value is not None:
            query = query.eq(column, value)
    return _rows(query.execute())


def _fail(code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


async def _read_access(user: CurrentUser) -> dict:
    access = await report_results_service._report_access(user, write=False)
    if user.role != "school_admin":
        raise _fail(
            status.HTTP_403_FORBIDDEN,
            "school_admin_required: Only a school administrator can view report settings previews.",
        )
    return access


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(0)


def _format_number(value: Decimal) -> str:
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return format(rounded.normalize(), "f")


def _default_scale(school_id: str) -> tuple[str, list[dict]]:
    scales = _select("grade_scales", school_id, is_default=True)
    if not scales:
        return grade_scale_service.DEFAULT_SCALE_NAME, grade_scale_service.default_bands_for_school(school_id)
    scale = scales[0]
    bands = _select("grade_scale_bands", school_id, scale_id=str(scale["id"]))
    if bands:
        bands.sort(key=lambda row: (row.get("sort_order", 0), str(row.get("min_percent", "0"))))
        bands = grade_scale_service.validate_bands(bands)
    else:
        bands = grade_scale_service.default_bands_for_school(school_id)
    return str(scale.get("name") or grade_scale_service.DEFAULT_SCALE_NAME), bands


def _sample_score(class_id: str, subject_id: str, component_id: str, maximum: Decimal) -> str:
    """Stable fictional score in the 65–95% range, derived only from config IDs."""
    seed = f"schoolpay-sample:{class_id}:{subject_id}:{component_id}".encode("utf-8")
    percentage = Decimal(65 + hashlib.sha256(seed).digest()[0] % 31) / Decimal(100)
    return _format_number(maximum * percentage)


def _summary_data(user: CurrentUser, class_id: str, access: dict) -> tuple[dict, dict, list[dict]]:
    school_id = str(user.school_id)
    classes = _select("classes", school_id, id=str(class_id))
    if not classes:
        raise _fail(status.HTTP_404_NOT_FOUND, "class_not_found: The selected class was not found in your school.")
    school_class = classes[0]

    settings_rows = _select("report_settings", school_id)
    settings = {**DEFAULT_SETTINGS, **(settings_rows[0] if settings_rows else {})}
    settings["show_position"] = report_position_service.effective_show_position(
        school_id, str(class_id), client=supabase_admin,
    )

    scale_name, bands = _default_scale(school_id)
    components = _select("assessment_components", school_id, is_active=True)
    components.sort(key=lambda row: (row.get("sort_order", 0), str(row.get("name") or "").lower()))
    component_rows = [{
        "id": str(row["id"]),
        "name": row.get("name") or "Assessment",
        "max_score": _format_number(_decimal(row.get("max_score"))),
        "sort_order": row.get("sort_order", 0),
    } for row in components]
    component_total = sum((_decimal(row["max_score"]) for row in component_rows), Decimal(0))

    mappings = _select("class_subjects", school_id, class_id=str(class_id), is_active=True)
    subject_ids = {str(row.get("subject_id")) for row in mappings if row.get("subject_id")}
    subjects = [
        row for row in _select("subjects", school_id, is_active=True)
        if str(row.get("id")) in subject_ids
    ]
    subjects.sort(key=lambda row: str(row.get("name") or "").lower())
    sample_subjects = [{
        "id": str(row["id"]),
        "name": row.get("name") or "Subject",
        "components": [dict(component) for component in component_rows],
    } for row in subjects]

    schools = _rows(
        supabase_admin.table("schools").select("id,name,logo_url")
        .eq("id", school_id).limit(1).execute()
    )
    school = schools[0] if schools else {"id": school_id, "name": "School"}
    module = {
        "state": access.get("state", "locked"),
        "watermark": bool(access.get("watermark")),
    }
    summary = {
        "class_id": str(class_id),
        "class_name": school_class.get("name") or str(class_id),
        "template_key": settings.get("template_key") or "classic",
        "school_motto": settings.get("school_motto"),
        "headteacher_name": settings.get("headteacher_name"),
        "decimals": int(settings.get("decimals") or 0),
        "next_term_begins": settings.get("next_term_begins"),
        "accent_color": settings.get("accent_color") or "#D4A843",
        "show_class_average": bool(settings.get("show_class_average", True)),
        "positions_override": next((
            bool(row.get("show_position"))
            for row in _select("report_class_settings", school_id, class_id=str(class_id))
        ), None),
        "positions_on": bool(settings["show_position"]),
        "hold_until_fees_cleared": bool(settings.get("hold_until_fees_cleared", False)),
        "grade_scale": {"name": scale_name, "bands": bands},
        "assessment_components": component_rows,
        "assessment_total_maximum": _format_number(component_total),
        "subjects_offered": len(sample_subjects),
        "subjects": sample_subjects,
        "module": module,
    }
    return summary, school, sample_subjects


async def get_settings_summary(user: CurrentUser, class_id: str) -> dict:
    access = await _read_access(user)
    summary, _school, _subjects = _summary_data(user, class_id, access)
    # The summary need not expose storage URLs or internal sample score data.
    return summary


async def build_sample_pdf(user: CurrentUser, class_id: str, template_key: str) -> bytes:
    access = await _read_access(user)
    if template_key not in {"classic", "compact"}:
        raise _fail(status.HTTP_400_BAD_REQUEST, "template_invalid: Choose a supported report-card template.")
    summary, school, subjects = _summary_data(user, class_id, access)
    settings = {
        **DEFAULT_SETTINGS,
        "template_key": template_key,
        "school_motto": summary["school_motto"],
        "headteacher_name": summary["headteacher_name"],
        "decimals": summary["decimals"],
        "next_term_begins": summary["next_term_begins"],
        "accent_color": summary["accent_color"],
        "show_class_average": summary["show_class_average"],
        "show_position": summary["positions_on"],
        "hold_until_fees_cleared": summary["hold_until_fees_cleared"],
    }

    scores = []
    for subject in subjects:
        for component in subject["components"]:
            scores.append({
                "student_id": SAMPLE_STUDENT_ID,
                "subject_id": subject["id"],
                "component_id": component["id"],
                "score": _sample_score(
                    str(class_id), subject["id"], component["id"], _decimal(component["max_score"]),
                ),
            })
    result = compute_arm_results({
        "students": [{
            "id": SAMPLE_STUDENT_ID,
            "full_name": "Sample Student",
            "admission_number": "SAMPLE",
        }],
        "subjects": subjects,
        "scores": scores,
        "bands": summary["grade_scale"]["bands"],
        "decimals": summary["decimals"],
        "show_position": summary["positions_on"],
        "show_class_average": summary["show_class_average"],
        "settings": settings,
    })
    result.update({
        "school": {"name": school.get("name") or "School"},
        "term": {"name": "Sample Preview"},
        "session": {"name": "Preview"},
        "class": {"id": str(class_id), "name": summary["class_name"]},
        "arm": None,
    })
    card = build_card(result, SAMPLE_STUDENT_ID)
    card["sample_marker"] = SAMPLE_MARKER
    card["logo_bytes"] = get_school_logo_bytes(school.get("logo_url"))
    return render_report_pdf([card], watermark=bool(access.get("watermark")))
