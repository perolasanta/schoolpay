import hashlib
import hmac
import json

import pytest
from fastapi import BackgroundTasks
from starlette.requests import Request

from app.api.v1.endpoints import payments


class _Result:
    def __init__(self, data):
        self.data = data


class _PaymentsQuery:
    def __init__(self, db):
        self.db = db
        self.operation = "select"

    def select(self, *_args):
        return self

    def update(self, values):
        self.operation = "update"
        self.db.update_values = values
        return self

    def eq(self, *_args):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        if self.operation == "update":
            return _Result([self.db.payment])
        return _Result([self.db.payment])


class _FakeSupabase:
    def __init__(self, payment):
        self.payment = payment
        self.update_values = None

    def table(self, name):
        assert name == "payments"
        return _PaymentsQuery(self)


def _request(body: bytes, signature: str) -> Request:
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/payments/webhook/paystack",
            "headers": [(b"x-paystack-signature", signature.encode())],
        },
        receive=receive,
    )


@pytest.mark.asyncio
async def test_paystack_webhook_queues_payment_notification(monkeypatch):
    payment = {
        "id": "payment-1",
        "school_id": "school-1",
        "student_id": "student-1",
        "amount": 1500,
    }
    fake_db = _FakeSupabase(payment)
    event = {
        "event": "charge.success",
        "data": {
            "id": 12345,
            "status": "success",
            "reference": "reference-1",
            "amount": 155000,
            "metadata": {"invoice_id": "invoice-1", "payment_token": "token-1"},
        },
    }
    body = json.dumps(event).encode()
    signature = hmac.new(
        payments.settings.PAYSTACK_SECRET_KEY.encode(), body, hashlib.sha512
    ).hexdigest()

    async def log_activity_stub(**_kwargs):
        return None

    monkeypatch.setattr(payments, "supabase_admin", fake_db)
    monkeypatch.setattr(payments, "mark_webhook_event_seen", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(payments, "generate_receipt_number", lambda: "RCP-1")
    monkeypatch.setattr(payments, "log_activity", log_activity_stub)

    tasks = BackgroundTasks()
    result = await payments.paystack_webhook(_request(body, signature), tasks)

    assert result == {"status": "processed"}
    assert fake_db.update_values["status"] == "success"
    assert len(tasks.tasks) == 1
    task = tasks.tasks[0]
    assert task.func is payments.send_payment_success_notifications
    assert task.kwargs["payment_id"] == "payment-1"
    assert task.kwargs["amount"] == 1550.0
