import logging

import httpx

from app.main import configure_logging


def test_debug_httpx_call_never_logs_authorization_header(monkeypatch, caplog):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    loggers = ("httpx", "httpcore", "hpack", "h2")
    previous_levels = {name: logging.getLogger(name).level for name in loggers}
    root = logging.getLogger()
    previous_root_level = root.level
    secret_header_value = "Bearer test-only-header-value-should-not-appear"

    try:
        configure_logging()
        caplog.set_level(logging.DEBUG)

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["authorization"] == secret_header_value
            # Simulate a low-level debug path that would expose request headers
            # if the protocol logger were allowed to inherit DEBUG.
            logging.getLogger("httpcore").debug(
                "mock request headers: %s", request.headers
            )
            logging.getLogger("httpx").debug(
                "mock Authorization: %s", request.headers["authorization"]
            )
            return httpx.Response(200, json={"ok": True})

        transport = httpx.MockTransport(handler)
        with httpx.Client(transport=transport) as client:
            response = client.get(
                "https://example.invalid/health",
                headers={"Authorization": secret_header_value},
            )

        assert response.status_code == 200
        assert all(logging.getLogger(name).level == logging.WARNING for name in loggers)
        assert secret_header_value not in caplog.text
    finally:
        root.setLevel(previous_root_level)
        for name, level in previous_levels.items():
            logging.getLogger(name).setLevel(level)
