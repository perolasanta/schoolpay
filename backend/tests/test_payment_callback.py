"""Payment callback reference validation.

Regression tests for the 2026-12-31 Sentry issue: a probe request
GET /payments/callback?reference=' OR 1=1-- reached Supabase, which
answered Forbidden with an HTML page that supabase-py failed to parse
as JSON, producing an unhandled 500. Malformed references must now be
rejected with 400 before any query, and Supabase API/parse errors must
surface as a clean 404.
"""

import asyncio

import pytest
from fastapi import HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ValidationError

from app.api.v1.endpoints import payments


class Result:
    def __init__(self, data):
        self.data = data


class Query:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.eq_calls = []

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        self.eq_calls.append(args)
        return self

    def limit(self, *args, **kwargs):
        return self

    def execute(self):
        if self.error is not None:
            raise self.error
        return self.result


class FakeSupabase:
    def __init__(self, query):
        self.query = query
        self.tables = []

    def table(self, name):
        self.tables.append(name)
        return self.query


class ExplodingSupabase:
    """Fails the test if the endpoint queries the database at all."""

    def table(self, name):  # pragma: no cover - must not be reached
        raise AssertionError("database queried for a malformed reference")


def run_callback(monkeypatch, reference, supabase):
    monkeypatch.setattr(payments, "supabase_admin", supabase)
    monkeypatch.setattr(payments, "online_payments_enabled", lambda school_id: True)
    return asyncio.run(payments.payment_callback(reference=reference))


@pytest.mark.parametrize(
    "reference",
    [
        "' OR 1=1--",          # the exact Sentry probe
        "x' OR 1=1--",
        "ref with spaces",
        "ref;DROP TABLE payments",
        "ref<script>",
        "-leading-dash",
        "ref/slash",
        "a" * 101,             # over the length cap
    ],
)
def test_malformed_reference_rejected_before_query(monkeypatch, reference):
    with pytest.raises(HTTPException) as exc_info:
        run_callback(monkeypatch, reference, ExplodingSupabase())
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Invalid payment reference"


def test_empty_reference_is_400(monkeypatch):
    with pytest.raises(HTTPException) as exc_info:
        run_callback(monkeypatch, "", ExplodingSupabase())
    assert exc_info.value.status_code == 400


def test_unknown_reference_is_404(monkeypatch):
    supabase = FakeSupabase(Query(result=Result([])))
    with pytest.raises(HTTPException) as exc_info:
        run_callback(monkeypatch, "T123456789012345", supabase)
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Transaction not found"
    assert supabase.query.eq_calls == [("reference", "T123456789012345")]


def test_supabase_api_error_is_clean_404(monkeypatch):
    error = APIError({"message": "Forbidden", "code": "403"})
    supabase = FakeSupabase(Query(error=error))
    with pytest.raises(HTTPException) as exc_info:
        run_callback(monkeypatch, "T123456789012345", supabase)
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Transaction not found"


def test_supabase_html_parse_error_is_clean_404(monkeypatch):
    # Reproduce supabase-py's failure mode: parsing an HTML error page
    # as JSON raises pydantic ValidationError inside .execute().
    class _Model(BaseModel):
        message: str

    try:
        _Model.model_validate_json(b"<!DOCTYPE html><html></html>")
    except ValidationError as parse_error:
        error = parse_error
    supabase = FakeSupabase(Query(error=error))
    with pytest.raises(HTTPException) as exc_info:
        run_callback(monkeypatch, "T123456789012345", supabase)
    assert exc_info.value.status_code == 404


@pytest.mark.parametrize(
    "reference",
    [
        "T123456789012345",        # Paystack generated form
        "ref_abc-123.def=ghi",     # every allowed punctuation mark
        "a",                       # shortest possible
    ],
)
def test_legitimate_reference_reaches_query(monkeypatch, reference):
    row = {
        "id": "pay-1",
        "school_id": "school-1",
        "amount": 50000,
        "status": "success",
        "payment_method": "paystack",
        "receipt_number": "RCP-1",
        "payment_date": "2026-12-31",
        "reference": reference,
        "invoices": {
            "total_amount": 50000,
            "amount_paid": 50000,
            "status": "paid",
            "students": {"first_name": "Ada", "last_name": "Bello"},
            "terms": {"name": "First Term"},
        },
        "schools": {"name": "Example School"},
    }
    supabase = FakeSupabase(Query(result=Result([row])))
    response = run_callback(monkeypatch, reference, supabase)
    assert response.data["reference"] == reference
    assert response.data["status"] == "success"
    assert response.data["fully_paid"] is True
    assert supabase.query.eq_calls == [("reference", reference)]
