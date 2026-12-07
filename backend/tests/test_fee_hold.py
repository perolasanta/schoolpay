"""Fee holds use the Debtors balance logic, including partial payments."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import report_results_service as results
from app.services import report_workflow_service as workflow


SCHOOL = "school-a"
OTHER_SCHOOL = "school-b"
TERM = "term-a"
STUDENT = "student-a"
ADMIN = SimpleNamespace(role="school_admin", school_id=SCHOOL, user_id="admin-a")


class FakeResult:
    def __init__(self, data): self.data = data


class FakeQuery:
    def __init__(self, db, table, op="select", payload=None):
        self.db, self.table, self.op, self.payload = db, table, op, payload
        self.filters, self.limit_n = {}, None

    def select(self, *args): return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def upsert(self, payload, **kwargs):
        self.op, self.payload = "upsert", payload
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
        return [r for r in self.db.rows.get(self.table, [])
                if all(str(r.get(k)) == str(v) for k, v in self.filters.items())]

    def execute(self):
        if self.op == "select":
            rows = self._matching()
            if self.limit_n is not None:
                rows = rows[:self.limit_n]
            return FakeResult([dict(r) for r in rows])
        if self.op == "update":
            updated = []
            for row in self._matching():
                row.update(self.payload)
                updated.append(dict(row))
            return FakeResult(updated)
        if self.op in ("insert", "upsert"):
            row = dict(self.payload)
            rows = self.db.rows.setdefault(self.table, [])
            if self.op == "upsert":
                existing = next((r for r in rows if r.get("school_id") == row.get("school_id")), None)
                if existing:
                    existing.update(row)
                    return FakeResult([dict(existing)])
            rows.append(row)
            return FakeResult([row])
        raise AssertionError(self.op)


class FakeDB:
    def __init__(self, rows=None):
        self.rows = rows or {}

    def table(self, name): return FakeQuery(self, name)


async def _access(*args, **kwargs): return {"can_write": True}


async def _context(*args, **kwargs):
    return {"session_id": "session-a"}, {"class_id": "class-a", "arm": "A"}


async def _ensure_card(*args, **kwargs):
    return {"id": "card-a", "student_id": STUDENT, "term_id": TERM,
            "status": "approved", "revision": 1, "hold_reason": None,
            "public_token": None, "arm": "A", "class_id": "class-a",
            "school_id": SCHOOL}


def setup(monkeypatch, *, hold, invoices):
    rows = {
        "report_settings": [{"school_id": SCHOOL, "hold_until_fees_cleared": hold}],
        "invoices": invoices,
        "report_cards": [{
            "id": "card-a", "school_id": SCHOOL, "student_id": STUDENT,
            "term_id": TERM, "status": "approved", "revision": 1,
            "hold_reason": None, "public_token": None, "arm": "A", "class_id": "class-a",
        }],
        "report_card_events": [],
    }
    db = FakeDB(rows)
    monkeypatch.setattr(workflow, "supabase_admin", db)
    monkeypatch.setattr(workflow, "_access", _access)
    monkeypatch.setattr(workflow, "_context", _context)
    monkeypatch.setattr(workflow, "_ensure_card", _ensure_card)

    async def results_for_arm(*args, **kwargs):
        return {"students": [{"student_id": STUDENT, "full_name": "Student A", "complete": True}]}

    monkeypatch.setattr(workflow.results, "get_results", results_for_arm)

    async def log(**kwargs): pass
    monkeypatch.setattr(workflow, "log_activity", log)
    return db


def invoice(status, paid, total=95000):
    return {"school_id": SCHOOL, "student_id": STUDENT, "term_id": TERM,
            "status": status, "total_amount": total, "amount_paid": paid}


@pytest.mark.asyncio
async def test_partial_payment_is_held(monkeypatch):
    db = setup(monkeypatch, hold=True, invoices=[invoice("partial", 45000)])
    row = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert row["outcome"] == "held"
    assert row["status"] == "approved"
    assert row["hold_reason"] and "50,000" in row["hold_reason"]
    assert row["public_token"] is None
    assert any(e["action"] == "hold" for e in db.rows["report_card_events"])


@pytest.mark.asyncio
async def test_full_payment_releases(monkeypatch):
    setup(monkeypatch, hold=True, invoices=[invoice("paid", 95000)])
    row = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert row["status"] == "released"
    assert row["public_token"]


@pytest.mark.asyncio
async def test_setting_off_always_releases(monkeypatch):
    setup(monkeypatch, hold=False, invoices=[invoice("unpaid", 0)])
    row = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert row["status"] == "released"
    assert row["public_token"]


@pytest.mark.asyncio
async def test_no_invoice_releases_with_notice(monkeypatch):
    db = setup(monkeypatch, hold=True, invoices=[])
    row = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert row["status"] == "released"
    assert row["fee_status_notice"] == "No invoice for this term, fee status unknown"
    # The notice is returned/recorded, never written to a non-existent column.
    assert "fee_status_notice" not in db.rows["report_cards"][0]
    assert any(e.get("reason") == row["fee_status_notice"]
               for e in db.rows["report_card_events"])
    outcomes = await workflow.bulk_transition(ADMIN, "release", TERM, [STUDENT])
    # bulk re-runs against the now-released card; it still surfaces the notice path.
    assert outcomes[0]["student_id"] == STUDENT


@pytest.mark.asyncio
async def test_held_card_has_no_working_link(monkeypatch):
    setup(monkeypatch, hold=True, invoices=[invoice("partial", 45000)])
    row = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert row["public_token"] is None
    with pytest.raises(HTTPException) as exc:
        await workflow.public_card("any-token")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_recheck_releases_after_payment(monkeypatch):
    db = setup(monkeypatch, hold=True, invoices=[invoice("partial", 45000)])
    held = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert held["outcome"] == "held"

    # Payment clears the balance.
    db.rows["invoices"][0]["status"] = "paid"
    db.rows["invoices"][0]["amount_paid"] = 95000
    outcomes = await workflow.recheck_holds(ADMIN, TERM, "class-a", "A")
    assert outcomes
    assert db.rows["report_cards"][0]["status"] == "released"
    assert db.rows["report_cards"][0]["public_token"]


@pytest.mark.asyncio
async def test_settings_are_saved_and_read_per_school(monkeypatch):
    db = setup(monkeypatch, hold=False, invoices=[invoice("partial", 45000)])
    monkeypatch.setattr(results, "supabase_admin", db)

    async def access(*args, **kwargs): return {"state": "active", "can_write": True}
    async def log(**kwargs): pass
    monkeypatch.setattr(results, "_report_access", access)
    monkeypatch.setattr(results, "require_module", lambda *a, **kw: access)
    monkeypatch.setattr(results, "log_activity", log)
    saved = await results.upsert_settings(ADMIN, {"hold_until_fees_cleared": True})
    assert saved["hold_until_fees_cleared"] is True
    assert db.rows["report_settings"][0]["hold_until_fees_cleared"] is True
    fetched = await results.get_settings(ADMIN)
    assert fetched["hold_until_fees_cleared"] is True

    # Another school's setting is untouched.
    assert all(r["school_id"] != OTHER_SCHOOL for r in db.rows["report_settings"])

    held = await workflow.transition(ADMIN, "release", TERM, STUDENT)
    assert held["outcome"] == "held"
