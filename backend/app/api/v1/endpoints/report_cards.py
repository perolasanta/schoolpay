# app/api/v1/endpoints/report_cards.py
#
# /api/v1/report-cards/*
#
# Configuration writes: school_admin only.
# Score grid / bulk entry: school_admin or an assigned teacher.
# Every service call re-checks the report_cards module guard and takes
# school_id from the JWT user object.

import logging
import time
from collections import defaultdict, deque
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel

from app.core.security import CurrentUser, require_roles
from app.schemas.common import APIResponse
from app.schemas import report_cards as schemas
from app.services import report_academic_service as service
from app.services import grade_scale_service as scales
from app.services import report_results_service as results
from app.services import report_position_service as positions
from app.services import report_preview_service as previews
from app.utils.report_pdf import render_report_pdf

router = APIRouter(prefix="/report-cards", tags=["Report Cards"])
logger = logging.getLogger(__name__)

ADMIN = Depends(require_roles("school_admin"))
SCORE_USER = Depends(require_roles("school_admin", "teacher"))

# Simple in-memory per-user PDF rate limit: 10 previews per minute.
_PDF_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)
_PDF_WINDOW_SECONDS = 60
_PDF_MAX_PER_WINDOW = 10
_MAX_CLASS_PDF_STUDENTS = 200


def _check_pdf_rate(user: CurrentUser) -> None:
    key = str(user.user_id)
    now = time.monotonic()
    bucket = _PDF_ATTEMPTS[key]
    while bucket and now - bucket[0] > _PDF_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= _PDF_MAX_PER_WINDOW:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many report PDF previews. Try again shortly.",
        )
    bucket.append(now)


def _data(body: BaseModel) -> dict:
    return body.model_dump(exclude_unset=True)


# ── Subjects ────────────────────────────────────────────────

@router.get("/subjects", response_model=APIResponse[list[dict[str, Any]]])
async def list_subjects(
    active_only: bool = True,
    user: CurrentUser = ADMIN,
):
    return APIResponse(data=await service.list_subjects(user, active_only))


@router.post("/subjects", response_model=APIResponse[dict[str, Any]], status_code=201)
async def create_subject(body: schemas.SubjectCreate, user: CurrentUser = ADMIN):
    return APIResponse(
        data=await service.create_subject(user, _data(body)), message="Subject created"
    )


@router.patch("/subjects/{subject_id}", response_model=APIResponse[dict[str, Any]])
async def update_subject(
    subject_id: str, body: schemas.SubjectUpdate, user: CurrentUser = ADMIN
):
    return APIResponse(data=await service.update_subject(user, subject_id, _data(body)))


@router.post("/subjects/{subject_id}/deactivate", response_model=APIResponse[dict[str, Any]])
async def deactivate_subject(subject_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await service.deactivate_subject(user, subject_id))


# ── Class ↔ subject mapping ─────────────────────────────────

@router.get("/class-subjects", response_model=APIResponse[list[dict[str, Any]]])
async def list_class_subjects(user: CurrentUser = ADMIN):
    return APIResponse(data=await service.list_class_subjects(user))


@router.post("/class-subjects", response_model=APIResponse[dict[str, Any]], status_code=201)
async def create_class_subject(body: schemas.ClassSubjectCreate, user: CurrentUser = ADMIN):
    return APIResponse(
        data=await service.create_class_subject(user, _data(body)),
        message="Subject mapped to class",
    )


@router.patch("/class-subjects/{record_id}", response_model=APIResponse[dict[str, Any]])
async def update_class_subject(
    record_id: str, body: schemas.ClassSubjectUpdate, user: CurrentUser = ADMIN
):
    return APIResponse(
        data=await service.update_class_subject(user, record_id, _data(body))
    )


@router.post("/class-subjects/{record_id}/deactivate", response_model=APIResponse[dict[str, Any]])
async def deactivate_class_subject(record_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await service.deactivate_class_subject(user, record_id))


# ── Teacher assignments ─────────────────────────────────────

@router.get("/assignments/subject-teacher", response_model=APIResponse[list[dict[str, Any]]])
async def list_subject_teacher_assignments(user: CurrentUser = ADMIN):
    return APIResponse(data=await service.list_assignments(user, "subject_teacher"))


@router.post("/assignments/subject-teacher", response_model=APIResponse[dict[str, Any]], status_code=201)
async def create_subject_teacher_assignment(
    body: schemas.AssignmentCreate, user: CurrentUser = ADMIN
):
    data = _data(body)
    if not data.get("subject_id"):
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A subject is required.")
    return APIResponse(
        data=await service.create_assignment(user, "subject_teacher", data),
        message="Subject teacher assigned",
    )


@router.patch("/assignments/subject-teacher/{record_id}", response_model=APIResponse[dict[str, Any]])
async def update_subject_teacher_assignment(
    record_id: str, body: schemas.AssignmentUpdate, user: CurrentUser = ADMIN
):
    return APIResponse(
        data=await service.update_assignment(user, "subject_teacher", record_id, _data(body))
    )


@router.post("/assignments/subject-teacher/{record_id}/deactivate", response_model=APIResponse[dict[str, Any]])
async def deactivate_subject_teacher_assignment(record_id: str, user: CurrentUser = ADMIN):
    return APIResponse(
        data=await service.deactivate_assignment(user, "subject_teacher", record_id)
    )


@router.get("/assignments/class-teacher", response_model=APIResponse[list[dict[str, Any]]])
async def list_class_teacher_assignments(user: CurrentUser = ADMIN):
    return APIResponse(data=await service.list_assignments(user, "class_teacher"))


@router.post("/assignments/class-teacher", response_model=APIResponse[dict[str, Any]], status_code=201)
async def create_class_teacher_assignment(
    body: schemas.AssignmentCreate, user: CurrentUser = ADMIN
):
    return APIResponse(
        data=await service.create_assignment(user, "class_teacher", _data(body)),
        message="Class teacher assigned",
    )


@router.patch("/assignments/class-teacher/{record_id}", response_model=APIResponse[dict[str, Any]])
async def update_class_teacher_assignment(
    record_id: str, body: schemas.AssignmentUpdate, user: CurrentUser = ADMIN
):
    return APIResponse(
        data=await service.update_assignment(user, "class_teacher", record_id, _data(body))
    )


@router.post("/assignments/class-teacher/{record_id}/deactivate", response_model=APIResponse[dict[str, Any]])
async def deactivate_class_teacher_assignment(record_id: str, user: CurrentUser = ADMIN):
    return APIResponse(
        data=await service.deactivate_assignment(user, "class_teacher", record_id)
    )


# ── Assessment components ───────────────────────────────────

@router.get("/components", response_model=APIResponse[list[dict[str, Any]]])
async def list_components(
    active_only: bool = True,
    user: CurrentUser = ADMIN,
):
    return APIResponse(data=await service.list_components(user, active_only))


@router.post("/components", response_model=APIResponse[dict[str, Any]], status_code=201)
async def create_component(body: schemas.ComponentCreate, user: CurrentUser = ADMIN):
    data = _data(body)
    for key in ("max_score",):
        if key in data:
            data[key] = str(data[key])
    return APIResponse(
        data=await service.create_component(user, data), message="Component created"
    )


@router.patch("/components/{component_id}", response_model=APIResponse[dict[str, Any]])
async def update_component(
    component_id: str, body: schemas.ComponentUpdate, user: CurrentUser = ADMIN
):
    data = _data(body)
    if "max_score" in data:
        data["max_score"] = str(data["max_score"])
    return APIResponse(data=await service.update_component(user, component_id, data))


@router.post("/components/{component_id}/deactivate", response_model=APIResponse[dict[str, Any]])
async def deactivate_component(component_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await service.deactivate_component(user, component_id))


# ── Scores ──────────────────────────────────────────────────

@router.get("/scores/my-assignments", response_model=APIResponse[dict[str, Any]])
async def my_assignments(term_id: Optional[str] = None, user: CurrentUser = SCORE_USER):
    return APIResponse(data=await service.list_my_assignments(user, term_id))


@router.get("/my-arms", response_model=APIResponse[list[dict[str, Any]]])
async def my_arms(term_id: Optional[str] = None, user: CurrentUser = SCORE_USER):
    return APIResponse(data=await service.list_my_arms(user, term_id))


@router.get("/scores/grid", response_model=APIResponse[schemas.ScoreGridResponse])
async def score_grid(
    class_id: str,
    subject_id: str,
    term_id: str,
    arm: Optional[str] = None,
    user: CurrentUser = SCORE_USER,
):
    return APIResponse(data=await service.get_score_grid(user, class_id, arm, subject_id, term_id))


@router.put("/scores/bulk", response_model=APIResponse[schemas.ScoreBulkUpsertResult])
async def bulk_scores(body: schemas.ScoreBulkUpsertRequest, user: CurrentUser = SCORE_USER):
    data = _data(body)
    data["rows"] = [
        {**row, "score": str(row["score"])} for row in data.get("rows", [])
    ]
    result = await service.bulk_upsert_scores(user, data)
    message = "Scores saved" if not result["errors"] else "Some scores were not saved"
    return APIResponse(data=result, message=message)


# ── Grade scales ────────────────────────────────────────────

@router.get("/grade-scales", response_model=APIResponse[list[dict[str, Any]]])
async def list_grade_scales(user: CurrentUser = ADMIN):
    return APIResponse(data=await scales.list_scales(user))


@router.post("/grade-scales", response_model=APIResponse[dict[str, Any]], status_code=201)
async def create_grade_scale(body: schemas.GradeScaleCreate, user: CurrentUser = ADMIN):
    return APIResponse(data=await scales.create_scale(user, _data(body)), message="Grade scale created")


@router.patch("/grade-scales/{scale_id}", response_model=APIResponse[dict[str, Any]])
async def update_grade_scale(
    scale_id: str, body: schemas.GradeScaleUpdate, user: CurrentUser = ADMIN
):
    return APIResponse(data=await scales.update_scale(user, scale_id, _data(body)))


@router.post("/grade-scales/{scale_id}/set-default", response_model=APIResponse[dict[str, Any]])
async def set_default_grade_scale(scale_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await scales.set_default(user, scale_id), message="Default scale updated")


@router.post("/grade-scales/{scale_id}/delete", response_model=APIResponse[dict[str, Any]])
async def delete_grade_scale(scale_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await scales.delete_scale(user, scale_id))


@router.post("/grade-scales/use-nigerian-default", response_model=APIResponse[dict[str, Any]])
async def use_nigerian_default_scale(user: CurrentUser = ADMIN):
    return APIResponse(
        data=await scales.use_nigerian_default(user),
        message="Nigerian default scale is now active.",
    )


# ── Report settings ─────────────────────────────────────────

@router.get("/settings", response_model=APIResponse[dict[str, Any]])
async def get_report_settings(user: CurrentUser = ADMIN):
    return APIResponse(data=await results.get_settings(user))


@router.put("/settings", response_model=APIResponse[dict[str, Any]])
async def put_report_settings(body: schemas.ReportSettingsUpdate, user: CurrentUser = ADMIN):
    return APIResponse(data=await results.upsert_settings(user, _data(body)))


@router.get("/settings/classes", response_model=APIResponse[dict[str, Any]])
async def get_class_positions(user: CurrentUser = ADMIN):
    return APIResponse(data=await positions.list_class_positions(user))


@router.put("/settings/classes", response_model=APIResponse[dict[str, Any]])
async def put_class_positions(body: schemas.ClassPositionsUpdate, user: CurrentUser = ADMIN):
    updates = [
        {"class_id": str(item.class_id), "show_position": item.show_position}
        for item in body.updates
    ]
    return APIResponse(data=await positions.set_class_positions(user, updates))


@router.get("/settings/summary", response_model=APIResponse[dict[str, Any]])
async def get_report_settings_summary(class_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await previews.get_settings_summary(user, class_id))


@router.get("/preview/sample")
async def sample_report_pdf(
    class_id: str,
    template_key: str = "classic",
    user: CurrentUser = ADMIN,
):
    _check_pdf_rate(user)
    pdf = await previews.build_sample_pdf(user, class_id, template_key)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Cache-Control": "no-store"},
    )


# ── Remarks ─────────────────────────────────────────────────

@router.get("/remarks", response_model=APIResponse[dict[str, Any]])
async def get_remarks(
    term_id: str, student_id: str, user: CurrentUser = SCORE_USER
):
    return APIResponse(data=await results.get_remarks(user, term_id, student_id))


@router.put("/remarks", response_model=APIResponse[dict[str, Any]])
async def put_remarks(
    term_id: str, student_id: str, body: schemas.RemarkUpdate,
    user: CurrentUser = SCORE_USER,
):
    return APIResponse(data=await results.put_remark(user, term_id, student_id, _data(body)))


# ── Results and preview PDFs ────────────────────────────────

@router.get("/results", response_model=APIResponse[dict[str, Any]])
async def get_results(
    term_id: str, class_id: str, arm: Optional[str] = None,
    user: CurrentUser = SCORE_USER,
):
    return APIResponse(data=await results.get_results(user, term_id, class_id, arm))


def _pdf_response(pdf: bytes) -> Response:
    return Response(content=pdf, media_type="application/pdf")


@router.get("/pdf/student")
async def student_pdf(
    term_id: str, student_id: str, user: CurrentUser = SCORE_USER,
):
    _check_pdf_rate(user)
    cards, watermark = await results.get_pdf_cards(
        user, term_id, student_id=student_id
    )
    return _pdf_response(render_report_pdf(cards, watermark=watermark))


@router.get("/pdf/class")
async def class_pdf(
    term_id: str, class_id: str, arm: Optional[str] = None,
    user: CurrentUser = SCORE_USER,
):
    _check_pdf_rate(user)
    cards, watermark = await results.get_pdf_cards(
        user, term_id, class_id=class_id, arm=arm
    )
    cap = int(cards[0].get("number_in_class", len(cards))) if cards else 0
    cards = cards[:min(len(cards), cap, _MAX_CLASS_PDF_STUDENTS)]
    return _pdf_response(render_report_pdf(cards, watermark=watermark))

# -- Approval/release workflow --------------------------------
from app.services import report_workflow_service as workflow
_PUBLIC_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)

@router.get('/workflow/status', response_model=APIResponse[dict[str, Any]])
async def workflow_status(term_id: str, class_id: str, arm: Optional[str] = None, user: CurrentUser = SCORE_USER):
    return APIResponse(data=await workflow.status_for_arm(user, term_id, class_id, arm))

@router.post('/workflow/action', response_model=APIResponse[dict[str, Any]])
async def workflow_action(body: schemas.WorkflowAction, user: CurrentUser = SCORE_USER):
    return APIResponse(data=await workflow.transition(user, body.action, str(body.term_id), str(body.student_id), body.reason))

@router.post('/workflow/bulk', response_model=APIResponse[list[dict[str, Any]]])
async def workflow_bulk(body: schemas.WorkflowBulkAction, user: CurrentUser = SCORE_USER):
    student_ids = [str(value) for value in body.student_ids]
    try:
        return APIResponse(data=await workflow.bulk_transition(user, body.action, str(body.term_id), student_ids))
    except Exception:
        # A batch error must not become a 500 with no per-student outcomes.
        logger.exception("Report card bulk workflow failed")
        return APIResponse(
            data=[{
                "student_id": student_id, "outcome": "error", "notice": None,
                "reason": "This report card could not be updated. Please try again.",
            } for student_id in student_ids],
            message="Some report cards could not be updated. Please try again.",
        )

@router.post('/workflow/recheck-holds', response_model=APIResponse[list[dict[str, Any]]])
async def workflow_recheck_holds(term_id: str, class_id: str, arm: Optional[str] = None, user: CurrentUser = ADMIN):
    return APIResponse(data=await workflow.recheck_holds(user, term_id, class_id, arm))

@router.post('/workflow/revoke-link', response_model=APIResponse[dict[str, Any]])
async def workflow_revoke_link(term_id: str, student_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await workflow.revoke_link(user, term_id, student_id))

@router.post('/workflow/regenerate-link', response_model=APIResponse[dict[str, Any]])
async def workflow_regenerate_link(term_id: str, student_id: str, user: CurrentUser = ADMIN):
    return APIResponse(data=await workflow.regenerate_link(user, term_id, student_id))

@router.get('/workflow/events', response_model=APIResponse[list[dict[str, Any]]])
async def workflow_events(term_id: str, student_id: str, user: CurrentUser = ADMIN):
    rows = workflow._rows(workflow.supabase_admin.table('report_card_events').select('*').eq('school_id', str(user.school_id)).eq('term_id', term_id).eq('student_id', student_id).order('created_at', desc=True).execute())
    return APIResponse(data=rows)

public_router = APIRouter(prefix='/public/report-card', tags=['Public Report Cards'])

def _public_fail():
    return HTTPException(status_code=404, detail="report_card_not_available: This report card link is invalid or has been revoked.")

def _check_public_rate(request: Request) -> None:
    key = request.client.host if request.client else 'unknown'
    now = time.monotonic(); bucket = _PUBLIC_ATTEMPTS[key]
    while bucket and now - bucket[0] > 60: bucket.popleft()
    if len(bucket) >= 60: raise HTTPException(status_code=429, detail='Too many public report-card requests.')
    bucket.append(now)

@public_router.get('/{token}')
async def public_report_card(token: str, request: Request, response: Response):
    try:
        _check_public_rate(request)
        card, snap = await workflow.public_card(token)
        response.headers.update({'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})
        return {'school_name': (snap.get('school') or {}).get('name'), 'student_name': (snap.get('student') or {}).get('full_name'), 'term': (snap.get('term') or {}).get('name'), 'session': (snap.get('session') or {}).get('name'), 'released_at': card.get('released_at')}
    except HTTPException:
        raise _public_fail()

@public_router.get('/{token}/pdf')
async def public_report_card_pdf(token: str, request: Request):
    try:
        _check_public_rate(request)
        _card, snap = await workflow.public_card(token)
        pdf = render_report_pdf([snap['card']], watermark=False)
        return Response(content=pdf, media_type='application/pdf', headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})
    except HTTPException:
        raise _public_fail()
