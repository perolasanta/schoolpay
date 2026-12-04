import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import staging_users


class Result:
    def __init__(self, data):
        self.data = data


class FakeTable:
    def __init__(self, rows):
        self.rows = rows
        self.action = None
        self.payload = None
        self.filters = {}
        self.row_limit = None

    def select(self, _columns):
        self.action = "select"
        return self

    def insert(self, payload):
        self.action = "insert"
        self.payload = dict(payload)
        return self

    def update(self, payload):
        self.action = "update"
        self.payload = dict(payload)
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, limit):
        self.row_limit = limit
        return self

    def execute(self):
        matches = [
            row for row in self.rows
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]
        if self.action == "select":
            if self.row_limit is not None:
                matches = matches[: self.row_limit]
            return Result([dict(row) for row in matches])
        if self.action == "update":
            for row in matches:
                row.update(self.payload)
            return Result([dict(row) for row in matches])
        if self.action == "insert":
            row = {"id": f"row-{len(self.rows) + 1}", **self.payload}
            self.rows.append(row)
            return Result([dict(row)])
        raise AssertionError(f"Unexpected operation: {self.action}")


class FakeClient:
    def __init__(self, **tables):
        self.rows = tables

    def table(self, name):
        return FakeTable(self.rows.setdefault(name, []))


class FakeAuthAdmin:
    def __init__(self, users=None):
        self.users = list(users or [])
        self.created = []
        self.updated = []

    def list_users(self, page=1, per_page=100):
        assert page == 1
        assert per_page == 100
        return self.users

    def create_user(self, attributes):
        self.created.append(dict(attributes))
        user = SimpleNamespace(id="auth-created", email=attributes["email"])
        self.users.append(user)
        return SimpleNamespace(user=user)

    def update_user_by_id(self, user_id, attributes):
        self.updated.append((user_id, dict(attributes)))
        return SimpleNamespace(user=SimpleNamespace(id=user_id))


def test_existing_auth_user_is_confirmed_and_password_is_updated():
    admin = FakeAuthAdmin([SimpleNamespace(id="auth-existing", email="STAGING.ADMIN@schoolpay.com.ng")])

    auth_id = staging_users._auth_user_id(
        admin,
        "staging.admin@schoolpay.com.ng",
        "temporary-test-password",
        "Staging Admin",
    )

    assert auth_id == "auth-existing"
    assert admin.created == []
    assert admin.updated == [
        (
            "auth-existing",
            {
                "email": "staging.admin@schoolpay.com.ng",
                "password": "temporary-test-password",
                "email_confirm": True,
                "user_metadata": {"full_name": "Staging Admin"},
            },
        )
    ]


def test_new_auth_user_is_created_as_email_confirmed():
    admin = FakeAuthAdmin()

    auth_id = staging_users._auth_user_id(
        admin,
        "staging.platform@schoolpay.com.ng",
        "temporary-test-password",
        "Staging Platform Admin",
    )

    assert auth_id == "auth-created"
    assert admin.created[0]["email_confirm"] is True
    assert admin.created[0]["password"] == "temporary-test-password"


def test_school_user_link_is_repeat_safe_and_sets_password_flags():
    client = FakeClient(users=[])
    args = {
        "school_id": "school-1",
        "auth_id": "auth-1",
        "full_name": "Staging Admin",
        "email": "staging.admin@schoolpay.com.ng",
        "role": "school_admin",
        "timestamp": "2026-12-04T12:00:00+00:00",
    }

    staging_users._upsert_school_user(client, **args)
    staging_users._upsert_school_user(client, **args)

    assert len(client.rows["users"]) == 1
    assert client.rows["users"][0]["must_change_password"] is False
    assert client.rows["users"][0]["password_changed_at"] == args["timestamp"]
    assert client.rows["users"][0]["auth_id"] == "auth-1"


def test_platform_user_link_is_repeat_safe():
    client = FakeClient(platform_users=[])
    args = {
        "auth_id": "auth-platform-1",
        "full_name": "Staging Support",
        "email": "staging.support@schoolpay.com.ng",
        "role": "platform_support",
    }

    staging_users._upsert_platform_user(client, **args)
    staging_users._upsert_platform_user(client, **args)

    assert len(client.rows["platform_users"]) == 1
    assert client.rows["platform_users"][0]["role"] == "platform_support"
    assert client.rows["platform_users"][0]["auth_id"] == "auth-platform-1"


def test_demo_expiry_is_at_least_one_year_and_repeat_safe():
    client = FakeClient(schools=[{"id": "demo-id", "subdomain": "demo", "mode": "demo"}])
    now = staging_users.datetime(2026, 12, 4, tzinfo=staging_users.timezone.utc)
    school = {"id": "demo-id", "demo_expires_at": None}

    staging_users._extend_demo_expiry(client, school, now)
    first_expiry = client.rows["schools"][0]["demo_expires_at"]
    staging_users._extend_demo_expiry(client, {"id": "demo-id", "demo_expires_at": first_expiry}, now)

    assert client.rows["schools"][0]["demo_expires_at"] == "2027-12-04T00:00:00+00:00"


def test_optional_test_school_is_created_in_schema_allowed_live_mode():
    client = FakeClient(schools=[])

    school = staging_users._ensure_test_school(client)

    assert school["name"] == "Staging Test School"
    assert school["mode"] == "live"
    assert school["subdomain"] == "staging-test"
