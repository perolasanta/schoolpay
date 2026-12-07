# app/utils/report_templates.py
#
# Code registry of report-card preview templates.
# Templates only read calculation output; they never query the DB.

from typing import Any

from app.services.report_position_service import school_default_show_position

TEMPLATES: dict[str, dict[str, Any]] = {
    "classic": {
        "label": "Classic",
        "description": (
            "Full Nigerian termly card: subject components, totals, percent, grade, "
            "class average and position, grading key and headteacher section."
        ),
        "columns": [
            "subject", "components", "total", "percent", "grade", "position"
        ],
        "show_grading_key": True,
        "compact": False,
    },
    "compact": {
        "label": "Compact",
        "description": (
            "Single-page smaller layout: one line per subject with total, percent and grade."
        ),
        "columns": ["subject", "total", "percent", "grade"],
        "show_grading_key": False,
        "compact": True,
    },
}


def get_template(template_key: str | None) -> dict[str, Any]:
    return TEMPLATES.get(template_key or "classic", TEMPLATES["classic"])


def list_templates() -> list[dict[str, Any]]:
    return [
        {"key": key, "label": value["label"], "description": value["description"]}
        for key, value in TEMPLATES.items()
    ]


def build_card(result: dict[str, Any], student_id: str) -> dict[str, Any]:
    """
    Project one student's calculated results into a template-ready card.
    `result` is the output of report_calc_service.compute_arm_results().
    """
    template_key = (result.get("settings") or {}).get("template_key") or "classic"
    template = get_template(template_key)
    # The effective per-class value is already fixed in the calculated result;
    # hide both the subject column and the overall position line when it is off.
    show_position = (
        bool(result["show_position"]) if "show_position" in result
        else school_default_show_position(result.get("settings"))
    )
    if not show_position:
        template = {**template, "columns": [
            key for key in template.get("columns") or [] if key != "position"
        ]}
    student = next(
        (row for row in result.get("students", []) if str(row["student_id"]) == str(student_id)),
        None,
    )
    if not student:
        raise ValueError("student_not_in_results")

    remarks = (result.get("remarks") or {}).get(str(student_id), {})
    return {
        "template_key": template_key,
        "template": template,
        "show_position": show_position,
        "school": result.get("school") or {},
        "term": result.get("term") or {},
        "session": result.get("session") or {},
        "class": result.get("class") or {},
        "arm": result.get("arm"),
        "settings": result.get("settings") or {},
        "student": student,
        "subjects": student.get("subjects") or [],
        "bands": result.get("bands") or [],
        "number_in_class": result.get("number_in_class", 0),
        "class_teacher_remark": remarks.get("class_teacher_remark") or "",
        "principal_remark": remarks.get("principal_remark") or "",
    }
