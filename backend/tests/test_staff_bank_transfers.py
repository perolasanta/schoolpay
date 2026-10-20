from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import BackgroundTasks, HTTPException

from app.api.v1.endpoints import payments
from app.schemas.payments import BankTransferRequest, ApproveTransferRequest, ApprovalStatus


SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
USER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
INVOICE_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
PAYMENT_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


class TransferDB:
    def __init__(self, school_id):
        self.payload = None

    def require_one(self, table, record_id, columns):
        return {"student_id": "student-1", "payment_token": "token-1"}

    def insert(self, table, payload):
        self.payload = payload.copy()
        return {**payload, "id": str(PAYMENT_ID)}


def make_user(role="bursar"):
    return SimpleNamespace(school_id=SCHOOL_ID, user_id=USER_ID, role=role)


def make_body(confirmed):
    return BankTransferRequest(
        invoice_id=INVOICE_ID, amount="125.00", reference="BANK-123", confirmed_in_bank=confirmed
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "confirmed,require_approval,role,expected_status,expected_approval",
    [
        (True, False, "bursar", "success", "approved"),
        (False, False, "bursar", "pending", "pending_approval"),
        (True, True, "bursar", "pending", "pending_approval"),
        (True, False, "teacher", "pending", "pending_approval"),
    ],
)
async def test_record_bank_transfer_confirmation_rules(
    monkeypatch, confirmed, require_approval, role, expected_status, expected_approval
):
    db = TransferDB(str(SCHOOL_ID))
    events = []
    monkeypatch.setattr(payments, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(payments, "_requires_transfer_approval", lambda school_id: require_approval)
    monkeypatch.setattr(payments, "generate_receipt_number", lambda: "RCP-123")
    monkeypatch.setattr(payments, "log_activity", lambda **kwargs: _async_append(events, kwargs))
    monkeypatch.setattr(payments, "capture_payment_error", lambda **kwargs: None)

    result = await payments.record_bank_transfer(
        make_body(confirmed), BackgroundTasks(), make_user(role)
    )

    assert result.data["status"] == expected_status
    assert result.data["approval_status"] == expected_approval
    assert bool(result.data.get("receipt_number")) is (expected_status == "success")
    assert events[0]["action"] == (
        "payment.transfer_confirmed_by_staff" if expected_status == "success" else "payment.transfer_submitted"
    )


async def _async_append(target, item):
    target.append(item)


class Query:
    def __init__(self, result):
        self.result = result

    def eq(self, *args):
        return self

    def limit(self, *args):
        return self

    def execute(self):
        return SimpleNamespace(data=self.result)


@pytest.mark.asyncio
async def test_self_approval_block_when_required(monkeypatch):
    class DB:
        def select(self, *args):
            return Query([{"id": str(PAYMENT_ID), "recorded_by": str(USER_ID)}])

    monkeypatch.setattr(payments, "SchoolDB", lambda school_id: DB())
    monkeypatch.setattr(payments, "is_demo", lambda school_id: False)
    monkeypatch.setattr(payments, "_requires_transfer_approval", lambda school_id: True)
    monkeypatch.setattr(payments, "capture_payment_error", lambda **kwargs: None)
    body = ApproveTransferRequest(payment_id=PAYMENT_ID, action=ApprovalStatus.approved)

    with pytest.raises(HTTPException) as exc:
        await payments.approve_bank_transfer(body, BackgroundTasks(), make_user())
    assert exc.value.status_code == 403
    assert "another staff member" in exc.value.detail


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "existing,expected_status,expected_detail",
    [
        ({"approval_status": "pending_approval", "is_voided": False}, 409, "A receipt will be available once this transfer is approved."),
        ({"approval_status": "rejected", "is_voided": False}, 409, "This transfer was rejected, so no receipt is available."),
        ({"approval_status": "approved", "is_voided": True}, 409, "This payment was voided, so no receipt is available."),
    ],
)
async def test_receipt_rejection_branches(monkeypatch, existing, expected_status, expected_detail):
    class DB:
        calls = 0

        def select(self, *args):
            self.calls += 1
            return Query([] if self.calls == 1 else [{"id": str(PAYMENT_ID), **existing}])

    monkeypatch.setattr(payments, "SchoolDB", lambda school_id: DB())
    with pytest.raises(HTTPException) as exc:
        await payments.download_receipt_pdf(str(PAYMENT_ID), make_user())
    assert exc.value.status_code == expected_status
    assert exc.value.detail == expected_detail
