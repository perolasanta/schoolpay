import logging

from app.core import sentry as sentry_module
from app.core.config import settings

DUMMY_DSN = "https://public@example.invalid/1"


def test_init_sentry_with_dummy_dsn(monkeypatch, caplog):
    # app/main.py calls init_sentry() at import time — importing must succeed.
    import app.main  # noqa: F401

    monkeypatch.setattr(settings, "SENTRY_DSN", DUMMY_DSN)
    with caplog.at_level(logging.WARNING, logger="app.core.sentry"):
        sentry_module.init_sentry()  # must not raise

    assert "Sentry initialisation failed" not in caplog.text


def test_init_sentry_failure_is_logged_and_not_raised(monkeypatch, caplog):
    import app.main  # noqa: F401

    monkeypatch.setattr(settings, "SENTRY_DSN", DUMMY_DSN)

    def boom(**kwargs):
        raise RuntimeError("sentry sdk unavailable")

    monkeypatch.setattr(sentry_module.sentry_sdk, "init", boom)
    with caplog.at_level(logging.WARNING, logger="app.core.sentry"):
        sentry_module.init_sentry()  # must not raise

    assert "Sentry initialisation failed" in caplog.text
