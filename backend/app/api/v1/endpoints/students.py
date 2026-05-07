# app/api/v1/endpoints/students.py
# ============================================================
# Students endpoints:
#   GET  /students/class-summary   → class cards
#   GET  /students/arms            → arms for a class
#   GET  /students                 → paginated list with fee status
#   POST /students                 → create student (+ optional enroll)
#   GET  /students/{id}            → single student detail
#   PATCH /students/{id}           → update student info
#   PATCH /students/{id}/enrollment → update arm
#   POST /students/{id}/enroll     → enroll in a class/session
#   POST /students/bulk-enroll     → enroll many students at once
# ============================================================

import logging
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, File, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import openpyxl
import io
import httpx

from app.core.config import settings
from app.core.database import SchoolDB, make_query_client, supabase_admin
from app.core.security import TokenData, get_current_user, CurrentUser, require_roles, get_active_user
from app.schemas.students import (
    StudentCreate, StudentUpdate,
    EnrollmentCreate, BulkEnrollRequest, 
)
from app.schemas.common import APIResponse
from app.services.activity_service import log_activity

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/students", tags=["Students"])


# ── Class Summary ──────────────────────────────────────────────────────────

@router.get("/class-summary")
async def get_class_summary(
    session_id: Optional[str] = Query(None),
    current_user: TokenData = Depends(get_current_user),
):
    try:
        db = make_query_client()
        query = (
            db.table("v_class_summary")
            .select("*")
            .eq("school_id", current_user.school_id)
        )
        if session_id:
            query = query.eq("session_id", session_id)

        result = query.order("class_name").order("arm").execute()
        rows = getattr(result, "data", None) or []

        classes: dict = {}
        for row in rows:
            class_id = row["class_id"]
            if class_id not in classes:
                classes[class_id] = {
                    "class_id":          class_id,
                    "class_name":        row["class_name"],
                    "session_id":        row["session_id"],
                    "student_count":     0,
                    "total_invoiced":    0,
                    "total_collected":   0,
                    "total_outstanding": 0,
                    "paid_count":        0,
                    "partial_count":     0,
                    "unpaid_count":      0,
                    "collection_rate":   0,
                    "arms":              [],
                }
            cls = classes[class_id]
            cls["student_count"]     += row["student_count"]
            cls["total_invoiced"]    += float(row["total_invoiced"] or 0)
            cls["total_collected"]   += float(row["total_collected"] or 0)
            cls["total_outstanding"] += float(row["total_outstanding"] or 0)
            cls["paid_count"]        += row["paid_count"]
            cls["partial_count"]     += row["partial_count"]
            cls["unpaid_count"]      += row["unpaid_count"]
            if row["arm"]:
                cls["arms"].append({
                    "arm":               row["arm"],
                    "class_arm_name":    row["class_arm_name"],
                    "student_count":     row["student_count"],
                    "total_invoiced":    float(row["total_invoiced"] or 0),
                    "total_collected":   float(row["total_collected"] or 0),
                    "total_outstanding": float(row["total_outstanding"] or 0),
                    "paid_count":        row["paid_count"],
                    "partial_count":     row["partial_count"],
                    "unpaid_count":      row["unpaid_count"],
                    "collection_rate":   float(row["collection_rate"] or 0),
                })

        result_list = []
        for cls in classes.values():
            if cls["total_invoiced"] > 0:
                cls["collection_rate"] = round(
                    (cls["total_collected"] / cls["total_invoiced"]) * 100, 1
                )
            result_list.append(cls)

        return {"success": True, "data": result_list}

    except Exception as e:
        logger.error(f"class_summary error: {e}")
        raise HTTPException(status_code=500, detail="Failed to load class summary")


# ── Arms for a class ───────────────────────────────────────────────────────

@router.get("/arms")
async def get_arms_for_class(
    class_id: str = Query(...),
    session_id: Optional[str] = Query(None),
    current_user: TokenData = Depends(get_current_user),
):
    try:
        db = make_query_client()
        query = (
            db.table("student_enrollments")
            .select("arm")
            .eq("school_id", current_user.school_id)
            .eq("class_id", class_id)
            .not_.is_("arm", "null")
            .neq("arm", "")
        )
        if session_id:
            query = query.eq("session_id", session_id)
        result = query.execute()
        rows = getattr(result, "data", None) or []
        arms = sorted(set(r["arm"] for r in rows if r.get("arm")))
        return {"success": True, "data": arms}
    except Exception as e:
        logger.error(f"get_arms error: {e}")
        raise HTTPException(status_code=500, detail="Failed to load arms")


# ── List Students ──────────────────────────────────────────────────────────

@router.get("")
async def list_students(
    page:           int = Query(1, ge=1),
    page_size:      int = Query(50, ge=1, le=200),
    search:         Optional[str] = Query(None),
    admission_number: Optional[str] = Query(default=None),
    class_id:       Optional[str] = Query(None),
    arm:            Optional[str] = Query(None),
    session_id:     Optional[str] = Query(None),
    status:         Optional[str] = Query(None),
    payment_status: Optional[str] = Query(None),
    current_user:   TokenData = Depends(get_current_user),
):
    try:
        db = make_query_client()
        query = (
            db.table("v_student_fee_status")
            .select(
                "student_id, admission_number, first_name, last_name, "
                "full_name, guardian_name, guardian_phone, student_status, "
                "class_id, class_name, arm, class_arm_name, "
                "scholarship_percent, payment_status, total_amount, "
                "amount_paid, balance, is_overdue, invoice_id"
            )
            .eq("school_id", current_user.school_id)
        )
        if session_id:
            query = query.eq("session_id", session_id)
        if class_id:
            query = query.eq("class_id", class_id)
        if arm:
            query = query.eq("arm", arm.upper())
        if status:
            query = query.eq("student_status", status)
        if payment_status:
            query = query.eq("payment_status", payment_status)
        if admission_number:
            query = query.eq("admission_number", admission_number.strip())
        elif search:
            query = query.or_(
                f"full_name.ilike.%{search}%,"
                f"admission_number.ilike.%{search}%,"
                f"guardian_name.ilike.%{search}%"
            )

        count_result = query.execute()
        all_rows = getattr(count_result, "data", None) or []
        total = len(all_rows)

        offset = (page - 1) * page_size
        paginated = all_rows[offset: offset + page_size]

        items = []
        for s in paginated:
            items.append({
                "id":                  s.get("student_id"),
                "admission_number":    s.get("admission_number"),
                "first_name":          s.get("first_name"),
                "last_name":           s.get("last_name"),
                "full_name":           s.get("full_name"),
                "guardian_name":       s.get("guardian_name"),
                "guardian_phone":      s.get("guardian_phone"),
                "status":              s.get("student_status"),
                "class_name":          s.get("class_name"),
                "arm":                 s.get("arm"),
                "class_arm_name":      s.get("class_arm_name"),
                "scholarship_percent": s.get("scholarship_percent", 0),
                "payment_status":      s.get("payment_status"),
                "total_amount":        s.get("total_amount"),
                "amount_paid":         s.get("amount_paid"),
                "balance":             s.get("balance"),
                "is_overdue":          s.get("is_overdue"),
                "invoice_id":          s.get("invoice_id"),
            })

        return {
            "success": True,
            "data": {
                "items":       items,
                "total":       total,
                "page":        page,
                "page_size":   page_size,
                "total_pages": max(1, -(-total // page_size)),
            }
        }

    except Exception as e:
        logger.error(f"list_students error: {e}")
        raise HTTPException(status_code=500, detail="Failed to load students")


# ── Create Student ─────────────────────────────────────────────────────────

@router.post("", status_code=201)
async def create_student(
    body: StudentCreate,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar")),
):
    db = SchoolDB(str(user.school_id))

    existing = (
        db.select("students", "id")
        .eq("admission_number", body.admission_number)
        .limit(1)
        .execute()
    )
    if existing.data:
        raise HTTPException(
            status_code=409,
            detail=f"Admission number '{body.admission_number}' already exists in this school."
        )

    student_data = {
        "admission_number":      body.admission_number,
        "first_name":            body.first_name,
        "last_name":             body.last_name,
        "middle_name":           body.middle_name,
        "date_of_birth":         body.date_of_birth.isoformat() if body.date_of_birth else None,
        "gender":                body.gender.value if body.gender else None,
        "guardian_name":         body.guardian_name,
        "guardian_phone":        body.guardian_phone,
        "guardian_email":        body.guardian_email,
        "guardian_relationship": body.guardian_relationship,
        "alt_guardian_name":     body.alt_guardian_name,
        "alt_guardian_phone":    body.alt_guardian_phone,
        "scholarship_percent":   body.scholarship_percent,
        "has_sibling_discount":  body.has_sibling_discount,
        "state_of_origin":       body.state_of_origin,
        "lga":                   body.lga,
        "religion":              body.religion,
        "blood_group":           body.blood_group,
        "genotype":              body.genotype,
        "admission_date":        body.admission_date.isoformat() if body.admission_date else None,
        "created_by":            str(user.user_id),
    }

    student = db.insert("students", student_data)
    student_id = student["id"]
    student["full_name"] = f"{body.first_name} {body.last_name}"

    # Optional auto-enroll
    enrollment = None
    if body.class_id and body.session_id:
        db.require_one("classes",           str(body.class_id))
        db.require_one("academic_sessions", str(body.session_id))
        try:
            enrollment = db.insert("student_enrollments", {
                "student_id": student_id,
                "session_id": str(body.session_id),
                "class_id":   str(body.class_id),
            })
        except Exception as e:
            logger.warning(f"Auto-enrollment failed for {student_id}: {e}")

    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="student.created",
        entity_type="student",
        entity_id=student_id,
        metadata={
            "name":             student["full_name"],
            "admission_number": body.admission_number,
            "enrolled":         enrollment is not None,
        },
    )

    return APIResponse(
        data=student,
        message=f"Student '{student['full_name']}' created."
        + (" Enrolled in class." if enrollment else ""),
    )


# ── Get Single Student ─────────────────────────────────────────────────────

@router.get("/{student_id}")
async def get_student(
    student_id: UUID,
    user: CurrentUser = Depends(get_active_user),
):
    db = SchoolDB(str(user.school_id))
    result = (
        db.select("students", "*")
        .eq("id", str(student_id))
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Student not found")

    student = result.data[0]
    student["full_name"] = f"{student['first_name']} {student['last_name']}"

    # Attach current enrollment
    session_res = (
        db.select("academic_sessions", "id")
        .eq("is_active", True)
        .limit(1)
        .execute()
    )
    if session_res.data:
        enroll_res = (
            db.select("student_enrollments", "class_id, arm, classes(name)")
            .eq("student_id", str(student_id))
            .eq("session_id", session_res.data[0]["id"])
            .limit(1)
            .execute()
        )
        if enroll_res.data:
            e = enroll_res.data[0]
            student["current_class_id"] = e["class_id"]
            student["current_class"]    = (e.get("classes") or {}).get("name")
            student["current_arm"]      = e.get("arm")

    return APIResponse(data=student)


# ── Update Student ─────────────────────────────────────────────────────────

@router.patch("/{student_id}")
async def update_student(
    student_id: UUID,
    body: StudentUpdate,
    user: CurrentUser = Depends(require_roles("school_admin", "bursar")),
):
    db = SchoolDB(str(user.school_id))
    db.require_one("students", str(student_id))

    payload = body.model_dump(exclude_none=True)
    if not payload:
        raise HTTPException(status_code=400, detail="Nothing to update")

    if "gender" in payload and hasattr(payload["gender"], "value"):
        payload["gender"] = payload["gender"].value
    if "status" in payload and hasattr(payload["status"], "value"):
        payload["status"] = payload["status"].value
    if "date_of_birth" in payload and payload["date_of_birth"]:
        payload["date_of_birth"] = payload["date_of_birth"].isoformat()

    updated = db.update("students", payload, record_id=str(student_id))
    updated["full_name"] = f"{updated['first_name']} {updated['last_name']}"

    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="student.updated",
        entity_type="student",
        entity_id=str(student_id),
        metadata={"fields_changed": list(payload.keys())},
    )

    return APIResponse(data=updated, message="Student updated successfully")


# ── Enroll Student ─────────────────────────────────────────────────────────

@router.post("/bulk-enroll", status_code=201)
async def bulk_enroll_students(
    body: BulkEnrollRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    db = SchoolDB(str(user.school_id))
    db.require_one("classes",           str(body.class_id))
    db.require_one("academic_sessions", str(body.session_id))

    enrolled_count = 0
    skipped_count  = 0
    errors         = []

    for student_id in body.student_ids:
        try:
            existing = (
                db.select("student_enrollments", "id")
                .eq("student_id", str(student_id))
                .eq("session_id", str(body.session_id))
                .limit(1)
                .execute()
            )
            if existing.data:
                skipped_count += 1
                continue
            db.insert("student_enrollments", {
                "student_id": str(student_id),
                "session_id": str(body.session_id),
                "class_id":   str(body.class_id),
            })
            enrolled_count += 1
        except Exception as e:
            errors.append({"student_id": str(student_id), "error": str(e)})

    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="student.bulk_enrolled",
        entity_type="class",
        entity_id=str(body.class_id),
        metadata={"enrolled": enrolled_count, "skipped": skipped_count},
    )

    return APIResponse(
        data={"enrolled_count": enrolled_count, "skipped_count": skipped_count, "errors": errors},
        message=f"Enrolled {enrolled_count} students. {skipped_count} already enrolled.",
    )


# ── Update Enrollment arm ──────────────────────────────────────────────────

class UpdateEnrollmentRequest(BaseModel):
    arm: Optional[str] = None


@router.post("/{student_id}/enroll", status_code=201)
async def enroll_student(
    student_id: UUID,
    body: EnrollmentCreate,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    db = SchoolDB(str(user.school_id))
    db.require_one("students",          str(student_id))
    db.require_one("classes",           str(body.class_id))
    db.require_one("academic_sessions", str(body.session_id))

    existing = (
        db.select("student_enrollments", "id, class_id")
        .eq("student_id", str(student_id))
        .eq("session_id", str(body.session_id))
        .limit(1)
        .execute()
    )

    if existing.data:
        updated = db.update(
            "student_enrollments",
            {"class_id": str(body.class_id)},
            record_id=existing.data[0]["id"],
        )
        msg = "Enrollment updated to new class"
        enrollment = updated
    else:
        enrollment = db.insert("student_enrollments", {
            "student_id": str(student_id),
            "session_id": str(body.session_id),
            "class_id":   str(body.class_id),
        })
        msg = "Student enrolled successfully"

    cls = db.require_one("classes", str(body.class_id), "id, name")
    enrollment["class_name"] = cls["name"]

    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="student.enrolled",
        entity_type="student",
        entity_id=str(student_id),
        metadata={"class_id": str(body.class_id), "session_id": str(body.session_id)},
    )

    return APIResponse(data=enrollment, message=msg)


# ── Bulk Enroll ────────────────────────────────────────────────────────────
#
# Add BulkImportResponse to schemas import or define inline
# ============================================================


# ── Bulk Import from Excel ────────────────────────────────────
@router.get("/bulk-import/template")
async def download_bulk_import_template(
):
    """
    Streams the public Supabase Storage template for bulk student import.
    """
    if not settings.STUDENT_IMPORT_TEMPLATE_URL:
        raise HTTPException(status_code=500, detail="Import template URL is not configured.")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(settings.STUDENT_IMPORT_TEMPLATE_URL)
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="Could not fetch import template.")
        filename = "SchoolPay_Student_Import_Template.xlsx"
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        }
        return StreamingResponse(
            iter([resp.content]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers=headers,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Template download failed: %s", exc)
        raise HTTPException(status_code=502, detail="Could not fetch import template.")


@router.post("/bulk-import", status_code=201)
async def bulk_import_students(
    file: UploadFile = File(...),
    session_id: Optional[str] = None,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Import students from a filled SchoolPay Excel template.
    - Creates students that don't exist (matched by admission_number)
    - Skips students that already exist
    - Auto-enrolls into class if class_name matches and session_id provided
    - Returns summary: created, skipped, errors
    """
   
    if not file.filename.endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only .xlsx files are accepted.")

    db = SchoolDB(str(user.school_id))

    # Read file into memory
    contents = await file.read()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(contents), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read file. Make sure it is a valid .xlsx file.")

    # Find the import sheet
    sheet = None
    for name in wb.sheetnames:
        if "import" in name.lower() or "student" in name.lower():
            sheet = wb[name]
            break
    if sheet is None:
        sheet = wb.active

    # Read headers from row 4 (our template puts headers there)
    # Also support row 1 for simple uploads without the title block
    headers = {}
    for row_num in [4, 1]:
        for col, cell in enumerate(next(sheet.iter_rows(min_row=row_num, max_row=row_num)), 1):
            val = str(cell.value or "").strip().lower()
            # Strip display labels — map to field names
            field_map = {
                "admission_number": "admission_number",
                "admission no.*":   "admission_number",
                "admission no*":    "admission_number",
                "first_name":       "first_name",
                "first name*":      "first_name",
                "last_name":        "last_name",
                "last name*":       "last_name",
                "middle_name":      "middle_name",
                "middle name":      "middle_name",
                "guardian_phone":   "guardian_phone",
                "guardian phone*":  "guardian_phone",
                "guardian_name":    "guardian_name",
                "guardian name":    "guardian_name",
                "guardian_relationship": "guardian_relationship",
                "relationship":     "guardian_relationship",
                "gender":           "gender",
                "date_of_birth":    "date_of_birth",
                "date of birth":    "date_of_birth",
                "class_name":       "class_name",
                "class name*":      "class_name",
                "scholarship_percent": "scholarship_percent",
                "scholarship %":    "scholarship_percent",
                "state_of_origin":  "state_of_origin",
                "state of origin":  "state_of_origin",
            }
            if val in field_map:
                headers[field_map[val]] = col
        if headers:
            data_start_row = row_num + 2 if row_num == 4 else row_num + 1
            break

    required = ["admission_number", "first_name", "last_name", "guardian_phone", "class_name"]
    missing = [f for f in required if f not in headers]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Required columns not found: {', '.join(missing)}. "
                   "Make sure you are using the SchoolPay import template."
        )

    # Load all classes for this school (for name → id mapping)
    classes_res = db.select("classes", "id, name").execute()
    class_map = {c["name"].strip().lower(): c["id"] for c in (classes_res.data or [])}

    # Resolve session_id — use provided or fall back to active session
    resolved_session_id = session_id
    if not resolved_session_id:
        active_session = (
            db.select("academic_sessions", "id")
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
        if active_session.data:
            resolved_session_id = active_session.data[0]["id"]

    created_count = 0
    skipped_count = 0
    error_count   = 0
    errors        = []

    def get_cell(row_cells, field):
        col = headers.get(field)
        if not col:
            return None
        cells = list(row_cells)
        if col - 1 >= len(cells):
            return None
        val = cells[col - 1].value
        return str(val).strip() if val is not None else None

    for row_num, row in enumerate(
        sheet.iter_rows(min_row=data_start_row, values_only=False), start=data_start_row
    ):
        # Skip empty rows
        admission = get_cell(row, "admission_number")
        if not admission or admission.lower() in ("admission_number", "admission no.*", ""):
            continue

        first_name  = get_cell(row, "first_name")
        last_name   = get_cell(row, "last_name")
        guardian_phone = get_cell(row, "guardian_phone")

        # Skip sample/header rows
        if first_name and first_name.lower() in ("first_name", "first name*"):
            continue

        # Validate required fields
        row_errors = []
        if not first_name:  row_errors.append("first_name missing")
        if not last_name:   row_errors.append("last_name missing")
        if not guardian_phone: row_errors.append("guardian_phone missing")

        if row_errors:
            error_count += 1
            errors.append({"row": row_num, "admission": admission, "errors": row_errors})
            continue

        # Check if student already exists
        existing = (
            db.select("students", "id")
            .eq("admission_number", admission)
            .limit(1)
            .execute()
        )
        if existing.data:
            skipped_count += 1
            continue

        # Resolve class
        class_name = get_cell(row, "class_name") or ""
        class_id   = class_map.get(class_name.strip().lower())
        if not class_id and class_name:
            # Try partial match
            for k, v in class_map.items():
                if class_name.lower() in k or k in class_name.lower():
                    class_id = v
                    break

        # Build student data
        dob_raw = get_cell(row, "date_of_birth")
        dob = None
        if dob_raw:
            try:
                from datetime import date as dt_date
                if isinstance(dob_raw, str):
                    dob = dob_raw[:10]  # take YYYY-MM-DD
                else:
                    dob = str(dob_raw)[:10]
            except Exception:
                dob = None

        scholarship_raw = get_cell(row, "scholarship_percent")
        try:
            scholarship = float(scholarship_raw) if scholarship_raw else 0.0
            scholarship = max(0.0, min(100.0, scholarship))
        except (ValueError, TypeError):
            scholarship = 0.0

        gender_raw = get_cell(row, "gender") or ""
        gender = gender_raw.lower() if gender_raw.lower() in ("male", "female") else None

        # Validate phone
        phone = guardian_phone.strip()
        if not phone.startswith("+"):
            phone = phone.replace(" ", "").replace("-", "")
            if phone.startswith("0"):
                phone = "+234" + phone[1:]

        student_data = {
            "admission_number":      admission,
            "first_name":            first_name,
            "last_name":             last_name,
            "middle_name":           get_cell(row, "middle_name"),
            "guardian_name":         get_cell(row, "guardian_name") or f"Guardian of {first_name}",
            "guardian_phone":        phone,
            "guardian_relationship": get_cell(row, "guardian_relationship") or "parent",
            "gender":                gender,
            "date_of_birth":         dob,
            "scholarship_percent":   scholarship,
            "state_of_origin":       get_cell(row, "state_of_origin"),
            "created_by":            str(user.user_id),
        }
        # Remove None values
        student_data = {k: v for k, v in student_data.items() if v is not None}

        try:
            student = db.insert("students", student_data)
            student_id = student["id"]

            # Auto-enroll if class and session are resolved
            if class_id and resolved_session_id:
                try:
                    db.insert("student_enrollments", {
                        "student_id": student_id,
                        "session_id": resolved_session_id,
                        "class_id":   class_id,
                    })
                except Exception:
                    pass  # enrollment failure doesn't block student creation

            created_count += 1
        except Exception as e:
            error_count += 1
            errors.append({"row": row_num, "admission": admission, "errors": [str(e)]})

    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="student.bulk_imported",
        entity_type="school",
        entity_id=str(user.school_id),
        metadata={
            "created": created_count,
            "skipped": skipped_count,
            "errors":  error_count,
            "file":    file.filename,
        },
    )

    return APIResponse(
        data={
            "created_count": created_count,
            "skipped_count": skipped_count,
            "error_count":   error_count,
            "errors":        errors[:20],  # cap at 20 to avoid huge response
        },
        message=f"Import complete. {created_count} created, {skipped_count} skipped, {error_count} errors.",
    )


# ── Promote Class ─────────────────────────────────────────────
class PromoteClassRequest(BaseModel):
    from_class_id:  UUID
    to_class_id:    UUID
    from_session_id: UUID
    to_session_id:  UUID
    # Per-student overrides — students NOT to promote
    repeat_student_ids:   List[UUID] = []   # stay in same class
    withdraw_student_ids: List[UUID] = []   # mark as withdrawn, don't enroll


@router.post("/promote", status_code=200)
async def promote_class(
    body: PromoteClassRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Promote all students in from_class (from_session) to to_class (to_session).

    Handles three cases:
    - Normal students    → enrolled in to_class for to_session
    - repeat_student_ids → enrolled in from_class for to_session (repeat year)
    - withdraw_student_ids → status set to 'withdrawn', not enrolled

    Skips students already enrolled in to_session (safe to re-run).
    """
    db = SchoolDB(str(user.school_id))

    # Verify all classes and sessions belong to this school
    db.require_one("classes",           str(body.from_class_id))
    db.require_one("classes",           str(body.to_class_id))
    db.require_one("academic_sessions", str(body.from_session_id))
    db.require_one("academic_sessions", str(body.to_session_id))

    # Get all active students enrolled in from_class for from_session
    enrollments = (
        db.select("student_enrollments", "student_id, students(status)")
        .eq("class_id",   str(body.from_class_id))
        .eq("session_id", str(body.from_session_id))
        .eq("is_active",  True)
        .execute()
    )
    if not enrollments.data:
        raise HTTPException(
            status_code=404,
            detail="No active students found in this class for the selected session."
        )

    promoted_count  = 0
    repeated_count  = 0
    withdrawn_count = 0
    skipped_count   = 0
    errors          = []

    repeat_ids   = {str(sid) for sid in body.repeat_student_ids}
    withdraw_ids = {str(sid) for sid in body.withdraw_student_ids}

    for enr in enrollments.data:
        student_id = str(enr["student_id"])
        student_status = (enr.get("students") or {}).get("status", "active")

        # Skip already withdrawn/graduated students
        if student_status in ("withdrawn", "graduated", "deceased"):
            skipped_count += 1
            continue

        # Check if already enrolled in to_session
        already = (
            db.select("student_enrollments", "id")
            .eq("student_id", student_id)
            .eq("session_id", str(body.to_session_id))
            .limit(1)
            .execute()
        )
        if already.data:
            skipped_count += 1
            continue

        try:
            if student_id in withdraw_ids:
                # Mark as withdrawn
                supabase_admin.table("students").update({
                    "status":     "withdrawn",
                    "is_active":  False,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }).eq("id", student_id).execute()
                withdrawn_count += 1

            elif student_id in repeat_ids:
                # Enroll in SAME class for new session
                db.insert("student_enrollments", {
                    "student_id": student_id,
                    "session_id": str(body.to_session_id),
                    "class_id":   str(body.from_class_id),
                })
                repeated_count += 1

            else:
                # Normal promotion — enroll in next class
                db.insert("student_enrollments", {
                    "student_id": student_id,
                    "session_id": str(body.to_session_id),
                    "class_id":   str(body.to_class_id),
                })
                promoted_count += 1

        except Exception as e:
            errors.append({"student_id": student_id, "error": str(e)})

    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="student.class_promoted",
        entity_type="class",
        entity_id=str(body.from_class_id),
        metadata={
            "from_class":  str(body.from_class_id),
            "to_class":    str(body.to_class_id),
            "promoted":    promoted_count,
            "repeated":    repeated_count,
            "withdrawn":   withdrawn_count,
            "skipped":     skipped_count,
        },
    )

    return APIResponse(
        data={
            "promoted_count":  promoted_count,
            "repeated_count":  repeated_count,
            "withdrawn_count": withdrawn_count,
            "skipped_count":   skipped_count,
            "errors":          errors,
        },
        message=(
            f"Promotion complete. "
            f"{promoted_count} promoted, "
            f"{repeated_count} repeating, "
            f"{withdrawn_count} withdrawn, "
            f"{skipped_count} skipped."
        ),
    )

@router.patch("/{student_id}/enrollment")
async def update_enrollment(
    student_id: UUID,
    body: UpdateEnrollmentRequest,
    current_user: TokenData = Depends(get_current_user),
):
    db = make_query_client()
    student_check = (
        db.table("students")
        .select("id, school_id")
        .eq("id", str(student_id))
        .eq("school_id", current_user.school_id)
        .limit(1)
        .execute()
    )
    if not (getattr(student_check, "data", None) or []):
        raise HTTPException(status_code=404, detail="Student not found")

    arm_value = None
    if body.arm is not None:
        arm_value = body.arm.strip().upper() or None

    try:
        session_result = (
            db.table("academic_sessions")
            .select("id")
            .eq("school_id", current_user.school_id)
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
        sessions = getattr(session_result, "data", None) or []
        if not sessions:
            raise HTTPException(status_code=400, detail="No active academic session found")

        session_id = sessions[0]["id"]
        db.table("student_enrollments") \
            .update({"arm": arm_value}) \
            .eq("student_id", str(student_id)) \
            .eq("session_id", session_id) \
            .execute()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"update_enrollment error: {e}")
        raise HTTPException(status_code=500, detail="Failed to update arm")

    await log_activity(
        school_id=current_user.school_id,
        user_id=current_user.user_id,
        action="students.update_arm",
        entity_type="student",
        entity_id=str(student_id),
        metadata={"arm": arm_value},
    )

    return {"success": True, "data": {"arm": arm_value}}
