"""Bulk release must never 500 when an approved student has no invoice.

The fake DB below deliberately rejects payload keys that are not real columns of
schoolpay.report_cards, mirroring the PostgREST schema-cache error seen on staging.
"""
from types import SimpleNamespace

import pytest

from app.services import report_workflow_service as workflow


SCHOOL = "school-a"
TERM = "term-a"
SESSION = "session-a"
CLASS = "class-a"
ADMIN = SimpleNamespace(role="school_admin", school_id=SCHOOL, user_id="admin-a")

REPORT_CARD_COLUMNS = {
    "id", "school_id", "student_id", "term_id", "session_id", "class_id", "arm",
    "status", "revision", "submitted_by", "submitted_at", "reviewed_by",
    "reviewed_at", "approved_by", "approved_at", "released_by", "released_at",
    "hold_reason", "hold_checked_at", "public_token", "token_revoked_at",
    "current_snapshot_id", "created_at", "updated_at",
}

NOTICE = "No invoice for this term, fee status unknown"


class SchemaError(Exception):
    """Mimics PostgREST PGRST204 for an unknown column."""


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

    def select(self, *args):
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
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
        if self.op in ("insert", "update"):
            unknown = set(self.payload) - REPORT_CARD_COLUMNS if self.table == "report_cards" else set()
            if unknown:
                column = sorted(unknown)[0]
                raise SchemaError(
                    f"Could not find the '{column}' column of 'report_cards' in the schema cache"
                )
        if self.op == "select":
            rows = self._matching()
            if self.limit_n is not None:
                rows = rows[:self.limit_n]
            return FakeResult([dict(row) for row in rows])
        if self.op == "update":
            updated = []
            for row in self._matching():
                row.update(self.payload)
                updated.append(dict(row))
            return FakeResult(updated)
        if self.op == "insert":
            row = dict(self.payload)
            self.db.rows.setdefault(self.table, []).append(row)
            return FakeResult([row])
        raise AssertionError(self.op)


class FakeDB:
    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        return FakeQuery(self, name)


def card(student_id, status="approved"):
    return {
        "id": f"card-{student_id}", "school_id": SCHOOL, "student_id": student_id,
        "term_id": TERM, "session_id": SESSION, "class_id": CLASS, "arm": "A",
        "status": status, "revision": 1, "hold_reason": None, "public_token": None,
    }


def invoice(student_id, status, paid, total=95000):
    return {
        "school_id": SCHOOL, "student_id": student_id, "term_id": TERM,
        "status": status, "total_amount": total, "amount_paid": paid,
    }


def setup(monkeypatch):
    db = FakeDB({
        "report_settings": [{"school_id": SCHOOL, "hold_until_fees_cleared": True}],
        "terms": [{"id": TERM, "school_id": SCHOOL, "session_id": SESSION}],
        "student_enrollments": [
            {"school_id": SCHOOL, "student_id": sid, "session_id": SESSION,
             "class_id": CLASS, "arm": "A", "is_active": True}
            for sid in ("no-invoice", "partial", "paid")
        ],
        "report_cards": [card(sid) for sid in ("no-invoice", "partial", "paid")],
        "invoices": [
            invoice("partial", "partial", 45000),
            invoice("paid", "paid", 95000),
        ],
        "report_card_events": [],
    })
    monkeypatch.setattr(workflow, "supabase_admin", db)

    async def access(*args, **kwargs):
        return {"can_write": True}

    async def log(**kwargs):
        return None

    async def results_for_arm(*args, **kwargs):
        return {"students": [
            {"student_id": sid, "full_name": sid.title(), "complete": True}
            for sid in ("no-invoice", "partial", "paid")
        ]}

    monkeypatch.setattr(workflow, "_access", access)
    monkeypatch.setattr(workflow, "log_activity", log)
    monkeypatch.setattr(workflow.results, "get_results", results_for_arm)
    return db


@pytest.mark.asyncio
async def test_bulk_release_with_no_invoice_partial_and_paid(monkeypatch):
    db = setup(monkeypatch)
    outcomes = await workflow.bulk_transition(
        ADMIN, "release", TERM, ["no-invoice", "partial", "paid"]
    )

    by_student = {row["student_id"]: row for row in outcomes}
    assert len(outcomes) == 3
    assert by_student["no-invoice"]["outcome"] == "released"
    assert by_student["no-invoice"]["reason"] == NOTICE
    assert by_student["partial"]["outcome"] == "held"
    assert "50,000.00" in by_student["partial"]["reason"]
    assert by_student["paid"]["outcome"] == "released"

    by_id = {row["student_id"]: row for row in db.rows["report_cards"]}
    assert by_id["no-invoice"]["status"] == "released"
    assert by_id["no-invoice"]["public_token"]
    assert by_id["partial"]["status"] == "approved"
    assert by_id["paid"]["status"] == "released"
    assert not any(
        "fee_status_notice" in row for row in db.rows["report_cards"]
    ), "fee_status_notice is not a column of report_cards"
    assert any(
        event.get("reason") == NOTICE for event in db.rows["report_card_events"]
    )
