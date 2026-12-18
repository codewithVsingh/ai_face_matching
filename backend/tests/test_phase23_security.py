"""Phase 23 security review: properties that must keep holding in production."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app.config import get_settings
from app.mailer import MailError
from app.messaging import push
from app.web_security import validate_runtime_config


def test_a_push_service_that_redirects_is_not_followed():
    hits: list[str] = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(self.path)
            if self.path == "/start":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
            else:
                self.send_response(201)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with pytest.raises(MailError) as e:
            push._post(f"http://127.0.0.1:{srv.server_port}/start", b"x", {"Authorization": "vapid t=secret"})
        assert hits == ["/start"], "the redirect target must never be contacted"
        assert e.value.permanent
    finally:
        srv.shutdown()


def test_production_refuses_development_secrets(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "env", "production")
    monkeypatch.setattr(s, "public_url", "https://app.eventlens.example")
    monkeypatch.setattr(s, "register_enabled", True)
    monkeypatch.setattr(s, "secret_key", "dev-only-change-me")
    monkeypatch.setattr(s, "encryption_key", "")
    monkeypatch.setattr(s, "register_key", "")
    with pytest.raises(RuntimeError) as e:
        validate_runtime_config()
    msg = str(e.value)
    assert "AFM_SECRET_KEY" in msg and "AFM_ENCRYPTION_KEY" in msg and "AFM_REGISTER_KEY" in msg
    monkeypatch.setattr(s, "public_url", "http://app.eventlens.example")
    with pytest.raises(RuntimeError, match="https"):
        validate_runtime_config()


def test_api_docs_and_schema_are_not_served_outside_development():
    from app import main

    assert main._dev is True  # the test environment is development; the production switch is the line below
    src = Path(main.__file__).read_text(encoding="utf-8")
    assert 'docs_url="/docs" if _dev else None' in src and 'openapi_url="/openapi.json" if _dev else None' in src


def test_cookies_are_secure_everywhere_except_development(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "env", "production")
    assert s.cookie_secure is True
    monkeypatch.setattr(s, "env", "dev")
    assert s.cookie_secure is False
    src = Path("app/api/auth.py").read_text(encoding="utf-8")
    assert "httponly=True" in src and 'samesite="lax"' in src and "secure=settings.cookie_secure" in src
