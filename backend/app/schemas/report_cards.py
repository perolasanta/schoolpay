# app/schemas/report_cards.py
# API contracts for report-card academic setup and score entry.
# No calculation or grade-scale fields live here.

from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: Optional[str] = None
    is_active: bool = True


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    code: Optional[str] = None
    is_active: Optional[bool] = None


class ClassSubjectCreate(BaseModel):
    class_id: UUID
    subject_id: UUID
    arm: Optional[str] = None
    is_active: bool = True


class ClassSubjectUpdate(BaseModel):
    arm: Optional[str] = None
    is_active: Optional[bool] = None


class AssignmentCreate(BaseModel):
    user_id: UUID
    class_id: UUID
    session_id: UUID
    subject_id: Optional[UUID] = None  # required for subject-teacher assignments
    arm: Optional[str] = None
    is_active: bool = True


class AssignmentUpdate(BaseModel):
    user_id: Optional[UUID] = None
    class_id: Optional[UUID] = None
    session_id: Optional[UUID] = None
    subject_id: Optional[UUID] = None
    arm: Optional[str] = None
    is_active: Optional[bool] = None


class ComponentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    max_score: Decimal = Field(gt=0)
    sort_order: int = 0
    is_active: bool = True


class ComponentUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    max_score: Optional[Decimal] = Field(default=None, gt=0)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class ScoreCell(BaseModel):
    student_id: UUID
    component_id: UUID
    score: Decimal


class ScoreBulkUpsertRequest(BaseModel):
    class_id: UUID
    subject_id: UUID
    term_id: UUID
    arm: Optional[str] = None
    rows: list[ScoreCell] = Field(default_factory=list)


class ScoreError(BaseModel):
    row: Optional[int] = None
    student_id: Optional[str] = None
    component_id: Optional[str] = None
    field: str
    message: str


class ScoreBulkUpsertResult(BaseModel):
    saved: int
    errors: list[ScoreError] = Field(default_factory=list)


class BandCreate(BaseModel):
    min_percent: Decimal
    max_percent: Decimal
    grade: str = Field(min_length=1, max_length=5)
    descriptor: Optional[str] = None
    sort_order: int = 0


class GradeScaleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    is_default: bool = False
    bands: list[BandCreate]


class GradeScaleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    is_default: Optional[bool] = None
    bands: Optional[list[BandCreate]] = None


class ReportSettingsUpdate(BaseModel):
    template_key: Optional[str] = None
    school_motto: Optional[str] = None
    headteacher_name: Optional[str] = None
    show_position: Optional[bool] = None
    show_class_average: Optional[bool] = None
    decimals: Optional[int] = Field(default=None, ge=0, le=2)
    next_term_begins: Optional[str] = None
    accent_color: Optional[str] = None
    hold_until_fees_cleared: Optional[bool] = None


class ClassPositionOverride(BaseModel):
    class_id: UUID
    show_position: Optional[bool] = None  # null clears the override


class ClassPositionsUpdate(BaseModel):
    updates: list[ClassPositionOverride] = Field(default_factory=list)


class RemarkUpdate(BaseModel):
    class_teacher_remark: Optional[str] = None
    principal_remark: Optional[str] = None


class ScoreGridResponse(BaseModel):
    class_id: str
    arm: Optional[str]
    subject_id: str
    term_id: str
    session_id: str
    students: list[dict[str, Any]]
    components: list[dict[str, Any]]
    scores: dict[str, dict[str, Any]]


class WorkflowAction(BaseModel):
    action: str
    term_id: UUID
    student_id: UUID
    reason: Optional[str] = None


class WorkflowBulkAction(BaseModel):
    action: str
    term_id: UUID
    student_ids: list[UUID] = Field(default_factory=list)
