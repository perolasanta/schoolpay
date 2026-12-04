# app/api/v1/endpoints/report_cards.py
#
# /api/v1/report-cards/*
#
# Configuration writes: school_admin only.
# Score grid / bulk entry: school_admin or an assigned teacher.
# Every service call re-checks the report_cards module guard and takes
# school_id from the JWT user object.

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.core.security import CurrentUser, require_roles
from app.schemas.common import APIResponse
from app.schemas import report_cards as schemas
from app.services import report_academic_service as service

router = APIRouter(prefix="/report-cards", tags=["Report Cards"])

ADMIN = Depends(require_roles("school_admin"))
SCORE_USER = Depends(require_roles("school_admin", "teacher"))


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
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="subject_id is required")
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
async def my_assignments(user: CurrentUser = SCORE_USER):
    return APIResponse(data=await service.list_my_assignments(user))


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
