"""Per-class positions: overrides, fallbacks, results/PDF/snapshot, completeness, roles."""
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.v1.endpoints import report_cards
from app.core.security import CurrentUser, get_current_user
from app.services import grade_scale_service as scales
from app.services import report_calc_service as calc
from app.services import report_position_service as positions
from app.services import report_workflow_service as workflow
from app.utils.report_pdf import render_report_pdf
from app.utils.report_templates import build_card

SCHOOL = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_SCHOOL = "cccccccc-cccc-cccc-cccc-cccccccccccc"
JSS = "55555555-5555-5555-5555-555555555555"
SS = "66666666-6666-6666-6666-666666666666"
FOREIGN = "77777777-7777-7777-7777-777777777777"
TERM = "bbbb1111-1111-1111-1111-111111111111"
SESSION = "bbbb2222-2222-2222-2222-222222222222"
STUDENT_JSS = "33333333-3333-3333-3333-333333333333"
STUDENT_SS = "44444444-4444-4444-4444-444444444444"
ADMIN = SimpleNamespace(role="school_admin", school_id=SCHOOL, user_id="11111111-1111-1111-1111-111111111111")
TEACHER = SimpleNamespace(role="teacher", school_id=SCHOOL, user_id="22222222-2222-2222-2222-222222222222")


class FakeResult:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, db, table):
        self.db, self.table = db, table
        self.op = "select"
        self.payload = None
        self.filters = {}
        self.limit_n = None

    def select(self, *args): return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def upsert(self, payload, on_conflict=None):
        self.op, self.payload = "upsert", payload
        self.conflict = [key.strip() for key in (on_conflict or "").split(",") if key.strip()]
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, n):
        self.limit_n = n
        return self

    def is_(self, key, value):
        self.filters[key] = None if value == "null" else value
        return self

    def _matching(self):
        return [
            row for row in self.db.rows.get(self.table, [])
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]

    def execute(self):
        rows = self.db.rows.setdefault(self.table, [])
        if self.op == "select":
            found = self._matching()
            if self.limit_n is not None:
                found = found[:self.limit_n]
            return FakeResult([dict(row) for row in found])
        if self.op == "insert":
            row = dict(self.payload)
            rows.append(row)
            return FakeResult([row])
        if self.op == "upsert":
            keys = getattr(self, "conflict", []) or list(self.filters)
            existing = next((row for row in rows if all(
                str(row.get(key)) == str(self.payload.get(key)) for key in keys
            )), None)
            if existing:
                existing.update(self.payload)
            else:
                existing = dict(self.payload)
                rows.append(existing)
            return FakeResult([dict(existing)])
        if self.op == "update":
            found = self._matching()
            for row in found:
                row.update(self.payload)
            return FakeResult([dict(row) for row in found])
        if self.op == "delete":
            found = self._matching()
            self.db.rows[self.table] = [row for row in rows if row not in found]
            return FakeResult([dict(row) for row in found])
        raise AssertionError(self.op)


class FakeDB:
    def __init__(self, rows=None):
        self.rows = rows or {}

    def table(self, name):
        return FakeQuery(self, name)


def _seed_calc():
    return {
        "schools": [{"id": SCHOOL, "name": "Test School", "logo_path": None}],
        "academic_sessions": [{"id": SESSION, "school_id": SCHOOL, "name": "2025/2026"}],
        "terms": [{"id": TERM, "school_id": SCHOOL, "session_id": SESSION, "name": "First Term"}],
        "classes": [
            {"id": JSS, "school_id": SCHOOL, "name": "JSS 1"},
            {"id": SS, "school_id": SCHOOL, "name": "SS 1"},
            {"id": FOREIGN, "school_id": OTHER_SCHOOL, "name": "JSS 1"},
        ],
        "subjects": [{"id": "subject-1", "school_id": SCHOOL, "name": "Mathematics", "is_active": True}],
        "class_subjects": [
            {"id": str(uuid4()), "school_id": SCHOOL, "class_id": class_id,
             "arm": "A", "subject_id": "subject-1", "is_active": True}
            for class_id in (JSS, SS)
        ],
        "assessment_components": [
            {"id": "component-1", "school_id": SCHOOL, "name": "CA1",
             "max_score": "20", "is_active": True},
        ],
        "student_enrollments": [
            {"id": str(uuid4()), "school_id": SCHOOL, "student_id": student_id,
             "session_id": SESSION, "class_id": class_id, "arm": "A", "is_active": True}
            for class_id, student_id in ((JSS, STUDENT_JSS), (SS, STUDENT_SS))
        ],
        "students": [
            {"id": student_id, "school_id": SCHOOL, "first_name": "Sample",
             "last_name": "Student", "status": "active"}
            for student_id in (STUDENT_JSS, STUDENT_SS)
        ],
        "scores": [
            {"school_id": SCHOOL, "term_id": TERM, "student_id": student_id,
             "subject_id": "subject-1", "component_id": "component-1", "score": "15"}
            for student_id in (STUDENT_JSS, STUDENT_SS)
        ],
        "grade_scales": [],
        "grade_scale_bands": [],
        "report_settings": [{"school_id": SCHOOL, "show_position": True,
                             "template_key": "classic", "decimals": 1}],
        # SS 1 explicitly hides positions; JSS 1 falls back to the school default.
        "report_class_settings": [
            {"school_id": SCHOOL, "class_id": SS, "show_position": False},
        ],
        "student_remarks": [],
    }


def _result_for(db, class_id):
    data = calc.load_arm_data(SCHOOL, class_id, "A", TERM, SESSION)
    return calc.compute_arm_results(data)


def test_effective_show_position_override_and_fallback():
    db = FakeDB(_seed_calc())
    assert positions.effective_show_position(SCHOOL, JSS, client=db) is True
    assert positions.effective_show_position(SCHOOL, SS, client=db) is False
    db.rows["report_class_settings"][0]["show_position"] = True
    assert positions.effective_show_position(SCHOOL, SS, client=db) is True
    db.rows["report_class_settings"].clear()
    db.rows["report_settings"][0]["show_position"] = False
    assert positions.effective_show_position(SCHOOL, JSS, client=db) is False
    assert positions.school_default_show_position(None) is True


@pytest.mark.asyncio
async def test_ss_class_has_no_positions_in_results_pdf_and_snapshot(monkeypatch):
    db = FakeDB(_seed_calc())
    monkeypatch.setattr(calc, "supabase_admin", db)
    monkeypatch.setattr(workflow, "supabase_admin", db)
    monkeypatch.setattr(scales, "supabase_admin", db)

    ss_result = _result_for(db, SS)
    jss_result = _result_for(db, JSS)
    assert ss_result["show_position"] is False
    assert ss_result["students"][0]["position"] is None
    assert ss_result["subjects"][0]["positions"] == {}
    assert jss_result["show_position"] is True
    assert jss_result["students"][0]["position"] == 1

    ss_card = build_card(ss_result, STUDENT_SS)
    jss_card = build_card(jss_result, STUDENT_JSS)
    assert "position" not in ss_card["template"]["columns"]
    assert jss_card["show_position"] is True
    ss_pdf = render_report_pdf([ss_card])
    jss_pdf = render_report_pdf([jss_card])
    assert ss_pdf.startswith(b"%PDF") and jss_pdf.startswith(b"%PDF")
    assert b"Position" not in ss_pdf and b"Pos\n" not in ss_pdf
    assert b"Position" in jss_pdf

    async def get_results(user, term_id, class_id, arm):
        return ss_result

    monkeypatch.setattr(workflow.results, "get_results", get_results)
    card = {
        "id": "card-1", "school_id": SCHOOL, "student_id": STUDENT_SS,
        "term_id": TERM, "class_id": SS, "arm": "A", "revision": 1,
    }
    snapshot = await workflow._snapshot(ADMIN, card)
    frozen = snapshot["snapshot"]
    assert frozen["show_position"] is False
    assert frozen["card"]["student"]["position"] is None
    assert "position" not in frozen["card"]["template"]["columns"]


@pytest.mark.asyncio
async def test_completeness_rule_follows_class_value(monkeypatch):
    db = FakeDB({
        "report_settings": [{"school_id": SCHOOL, "show_position": True}],
        "grade_scales": [{"id": "scale-1", "school_id": SCHOOL, "is_default": True}],
        "report_class_settings": [{"school_id": SCHOOL, "class_id": SS, "show_position": False}],
        "report_cards": [],
        "report_card_events": [],
    })
    for student_id, class_id in ((STUDENT_JSS, JSS), (STUDENT_SS, SS)):
        db.rows["report_cards"].append({
            "id": f"card-{student_id}", "school_id": SCHOOL, "student_id": student_id,
            "term_id": TERM, "class_id": class_id, "arm": "A", "status": "draft",
            "revision": 1, "hold_reason": None, "public_token": None,
        })
    monkeypatch.setattr(workflow, "supabase_admin", db)

    async def access(*args, **kwargs): return {"can_write": True}

    async def context(user, term_id, student_id):
        class_id = SS if student_id == STUDENT_SS else JSS
        return {"id": TERM, "session_id": SESSION}, {"class_id": class_id, "arm": "A"}

    async def ensure_card(user, term_id, student_id):
        return next(row for row in db.rows["report_cards"] if row["student_id"] == student_id)

    async def results(user, term_id, class_id, arm):
        return {"students": [
            {"student_id": STUDENT_SS if class_id == SS else STUDENT_JSS,
             "full_name": "Student " + class_id, "complete": True, "missing": []},
            {"student_id": "other", "full_name": "Other", "complete": False,
             "missing": [{"subject": "Maths", "component": "CA1"}]},
        ]}

    async def log(**kwargs): return None

    monkeypatch.setattr(workflow, "_access", access)
    monkeypatch.setattr(workflow, "_context", context)
    monkeypatch.setattr(workflow, "_ensure_card", ensure_card)
    monkeypatch.setattr(workflow.results, "get_results", results)
    monkeypatch.setattr(workflow, "log_activity", log)

    # Positions off: an incomplete student in SS 1 does not block submission.
    row = await workflow.transition(ADMIN, "submit", TERM, STUDENT_SS)
    assert row["status"] == "submitted"

    # Positions on: the same incomplete data blocks JSS 1.
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(ADMIN, "submit", TERM, STUDENT_JSS)
    assert exc.value.status_code == 409
    assert "arm_incomplete:" in exc.value.detail


@pytest.mark.asyncio
async def test_release_requires_whole_arm_approval_only_when_positions_are_on(monkeypatch):
    for positions_on in (True, False):
        current_id, other_id = "current-student", "other-student"
        current_card = {
            "id": "current-card", "school_id": SCHOOL, "student_id": current_id,
            "term_id": TERM, "class_id": SS, "arm": "A", "status": "approved",
            "revision": 1, "hold_reason": None, "public_token": None,
        }
        other_card = {
            "id": "other-card", "school_id": SCHOOL, "student_id": other_id,
            "term_id": TERM, "class_id": SS, "arm": "A", "status": "draft",
        }
        db = FakeDB({
            "report_settings": [{"school_id": SCHOOL, "show_position": True,
                                 "hold_until_fees_cleared": False}],
            "report_class_settings": [{"school_id": SCHOOL, "class_id": SS,
                                       "show_position": positions_on}],
            "report_cards": [current_card, other_card],
            "report_card_events": [],
        })
        monkeypatch.setattr(workflow, "supabase_admin", db)

        async def access(*args, **kwargs): return {"can_write": True}
        async def context(*args):
            return ({"id": TERM, "session_id": SESSION},
                    {"class_id": SS, "arm": "A"})
        async def results_for_arm(*args):
            return {"students": [
                {"student_id": current_id, "full_name": "Current Student"},
                {"student_id": other_id, "full_name": "Other Student", "complete": False},
            ]}
        async def log(**kwargs): return None

        monkeypatch.setattr(workflow, "_access", access)
        monkeypatch.setattr(workflow, "_context", context)
        monkeypatch.setattr(workflow.results, "get_results", results_for_arm)
        monkeypatch.setattr(workflow, "_fee_status", lambda *args: {"balance": 0, "has_invoice": True})
        monkeypatch.setattr(workflow, "log_activity", log)

        if positions_on:
            with pytest.raises(HTTPException) as exc:
                await workflow.transition(ADMIN, "release", TERM, current_id)
            assert exc.value.status_code == 409
            assert "arm_not_approved:" in exc.value.detail
            assert "Other Student" in exc.value.detail
            assert db.rows["report_cards"][0]["status"] == "approved"
        else:
            released = await workflow.transition(ADMIN, "release", TERM, current_id)
            assert released["status"] == "released"


@pytest.mark.asyncio
async def test_class_positions_are_admin_scoped_and_school_isolated(monkeypatch):
    db = FakeDB(_seed_calc())
    db.rows["report_class_settings"] = []
    monkeypatch.setattr(positions, "supabase_admin", db)

    async def access(*args, **kwargs): return {"state": "active", "can_write": True, "watermark": False}
    async def log(**kwargs): return None
    monkeypatch.setattr(positions, "require_module", lambda *a, **kw: access)
    monkeypatch.setattr(positions, "log_activity", log)

    with pytest.raises(HTTPException) as exc:
        await positions.list_class_positions(TEACHER)
    assert exc.value.status_code == 403

    listing = await positions.list_class_positions(ADMIN)
    assert listing["school_default"] is True
    assert {row["class_id"] for row in listing["classes"]} == {JSS, SS}
    assert all(row["show_position"] is None for row in listing["classes"])

    await positions.set_class_positions(ADMIN, [
        {"class_id": JSS, "show_position": False},
        {"class_id": SS, "show_position": True},
    ])
    by_class = {row["class_id"]: row for row in (await positions.list_class_positions(ADMIN))["classes"]}
    assert by_class[JSS] == {"class_id": JSS, "class_name": "JSS 1", "show_position": False, "effective": False}
    assert by_class[SS]["show_position"] is True and by_class[SS]["effective"] is True

    # A class from another school cannot be overridden or seen.
    before = [dict(row) for row in db.rows["report_class_settings"]]
    with pytest.raises(HTTPException) as exc:
        await positions.set_class_positions(ADMIN, [
            {"class_id": JSS, "show_position": True},
            {"class_id": FOREIGN, "show_position": False},
        ])
    assert exc.value.status_code == 404
    assert db.rows["report_class_settings"] == before
    with pytest.raises(HTTPException) as exc:
        await positions.set_class_positions(ADMIN, [{"class_id": FOREIGN, "show_position": False}])
    assert exc.value.status_code == 404
    assert all(row["class_id"] != FOREIGN for row in db.rows["report_class_settings"])

    await positions.set_class_positions(ADMIN, [{"class_id": JSS, "show_position": None}])
    by_class = {row["class_id"]: row for row in (await positions.list_class_positions(ADMIN))["classes"]}
    assert by_class[JSS]["show_position"] is None and by_class[JSS]["effective"] is True


def test_class_positions_migration_has_table_rls_grants_and_rollback():
    root = Path(__file__).parents[2]
    sql = (root / "migrations/047_report_class_positions.sql").read_text()
    assert "CREATE TABLE IF NOT EXISTS schoolpay.report_class_settings" in sql
    assert "class_id uuid NOT NULL REFERENCES schoolpay.classes(id)" in sql
    assert "show_position boolean NOT NULL" in sql
    assert "UNIQUE (school_id, class_id)" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE schoolpay.report_class_settings TO service_role" in sql
    rollback = (root / "migrations/rollback/047_report_class_positions_rollback.sql").read_text()
    assert "DROP TABLE IF EXISTS schoolpay.report_class_settings" in rollback


def test_class_positions_endpoints_require_admin_and_use_jwt_school(monkeypatch):
    calls = []

    async def listing(user):
        calls.append(("list", str(user.school_id)))
        return {"school_default": True, "classes": []}

    async def setting(user, updates):
        calls.append(("set", str(user.school_id), updates))
        return {"school_default": True, "classes": []}

    monkeypatch.setattr(report_cards.positions, "list_class_positions", listing)
    monkeypatch.setattr(report_cards.positions, "set_class_positions", setting)

    def client(role):
        user = CurrentUser(
            user_id=UUID("11111111-1111-1111-1111-111111111111"),
            school_id=UUID(SCHOOL), role=role, email="u@example.com", full_name="U",
        )
        app = FastAPI()
        app.include_router(report_cards.router, prefix="/api/v1")
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)

    assert client("teacher").get("/api/v1/report-cards/settings/classes").status_code == 403
    assert client("teacher").put("/api/v1/report-cards/settings/classes", json={"updates": []}).status_code == 403

    response = client("school_admin").get("/api/v1/report-cards/settings/classes")
    assert response.status_code == 200 and response.json()["data"]["school_default"] is True
    response = client("school_admin").put(
        "/api/v1/report-cards/settings/classes",
        json={"updates": [{"class_id": JSS, "show_position": False}]},
    )
    assert response.status_code == 200
    assert calls == [
        ("list", SCHOOL),
        ("set", SCHOOL, [{"class_id": JSS, "show_position": False}]),
    ]
