"""Phase 7.1 / 7.2 / 7.4: sessions, CSRF, headers, CORS, body limits, rate limits, error safety.

Every control is checked from the outside (HTTP) against the real application and a real
PostgreSQL database, and the interesting ones have a "does the test fail without the control?"
partner in the report's mutation table.
"""

from __future__ import annotations

import threading

import pytest
from sqlalchemy import text

from app import ratelimit, web_security
from app.config import get_settings
from tests.conftest import PASSWORD, jpeg_bytes, new_event, register, upload

EVIL = {"Origin": "https://evil.example"}


# ---- sessions -----------------------------------------------------------------------------------
def test_login_errors_do_not_reveal_whether_an_account_exists(client, make_client):
    user = register(client, "real@example.com")
    other = make_client()
    wrong_pw = other.post("/api/auth/login", json={"email": user["email"], "password": "x" * 12})
    unknown = other.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "x" * 12}
    )
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json() == unknown.json()
    assert "hash" not in wrong_pw.text.lower() and "argon" not in wrong_pw.text.lower()


def test_logout_really_ends_the_session_even_if_the_cookie_is_replayed(client, owner):
    token = client.cookies.get("afm_session")
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("afm_session", token)  # an attacker who copied the cookie earlier
    assert client.get("/api/auth/me").status_code == 401


def test_expired_and_revoked_sessions_are_rejected_and_unknown_tokens_too(client, owner, db):
    assert client.get("/api/auth/me").status_code == 200
    db.execute(text("UPDATE user_session SET expires_at = now() - interval '1 second'"))
    db.commit()
    assert client.get("/api/auth/me").status_code == 401
    db.execute(
        text("UPDATE user_session SET expires_at = now() + interval '1 day', revoked_at = now()")
    )
    db.commit()
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set("afm_session", "not-a-real-token")
    assert client.get("/api/auth/me").status_code == 401


def test_a_deactivated_user_loses_access_immediately(client, owner, db):
    assert client.get("/api/auth/me").status_code == 200
    db.execute(text("UPDATE app_user SET is_active = false"))
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_login_issues_a_fresh_token_and_retires_the_one_the_browser_presented(client, owner):
    old = client.cookies.get("afm_session")
    r = client.post("/api/auth/login", json={"email": owner["email"], "password": PASSWORD})
    assert r.status_code == 200
    new = client.cookies.get("afm_session")
    assert new and new != old  # fixation: a pre-set token is never promoted to an authenticated one
    stale = client.__class__(client.app)
    stale.cookies.set("afm_session", old)
    assert stale.get("/api/auth/me").status_code == 401


def test_session_cookie_flags(client, monkeypatch):
    r = client.post(
        "/api/auth/register",
        json={"email": "flags@example.com", "password": PASSWORD, "display_name": "F"},
    )
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "secure" not in cookie  # dev over plain http
    monkeypatch.setattr(get_settings(), "env", "prod")  # hosted: cookies must be Secure
    r2 = client.post("/api/auth/login", json={"email": "flags@example.com", "password": PASSWORD})
    assert "secure" in r2.headers["set-cookie"].lower()


def test_unsafe_runtime_configuration_is_refused_outside_development(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "env", "prod")
    monkeypatch.setattr(s, "secret_key", "dev-only-change-me")
    with pytest.raises(RuntimeError, match="AFM_SECRET_KEY"):
        web_security.validate_runtime_config()
    monkeypatch.setattr(s, "secret_key", "x" * 40)
    with pytest.raises(RuntimeError, match="AFM_REGISTER_KEY"):
        web_security.validate_runtime_config()
    monkeypatch.setattr(s, "register_key", "y" * 40)
    monkeypatch.setattr(s, "encryption_key", "")
    with pytest.raises(RuntimeError, match="AFM_ENCRYPTION_KEY"):
        web_security.validate_runtime_config()
    monkeypatch.setattr(s, "encryption_key", "z" * 40)
    web_security.validate_runtime_config()  # all set: starts


def test_a_wildcard_cors_origin_is_not_a_valid_setting():
    from app.config import Settings

    with pytest.raises(ValueError):
        Settings(cors_origins="*")


# ---- CSRF / origin ------------------------------------------------------------------------------
def test_a_cross_site_post_with_a_valid_session_cookie_is_refused_and_changes_nothing(
    client, owner
):
    ev = new_event(client)
    a = upload(client, ev["id"], jpeg_bytes(1)).json()["id"]
    bad = client.post(f"/api/assets/{a}/trash", headers=EVIL)
    assert bad.status_code == 403 and bad.json()["code"] == "csrf_origin"
    trash = client.get(f"/api/events/{ev['id']}/assets", params={"trash": "true"}).json()
    assert not trash["items"]  # nothing happened
    assert (
        client.post(f"/api/assets/{a}/trash", headers={"Origin": "http://testserver"}).status_code
        == 200
    )


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "null"},
        {"Origin": "http://localhost:5173.evil.example"},
        {"Referer": "https://evil.example/page"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_other_cross_site_signals_are_refused(client, owner, headers):
    assert client.post("/api/auth/logout", headers=headers).status_code == 403


def test_login_cannot_be_forged_cross_site_either(client):
    r = client.post(
        "/api/auth/login", json={"email": "a@example.com", "password": "x" * 12}, headers=EVIL
    )
    assert r.status_code == 403


def test_the_portal_origin_and_configured_extra_origins_are_allowed(client, monkeypatch):
    body = {"email": "a@example.com", "password": "x" * 12}
    assert (
        client.post(
            "/api/auth/login", json=body, headers={"Origin": "http://localhost:5173"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login", json=body, headers={"Origin": "http://localhost:5174"}
        ).status_code
        == 403
    )
    monkeypatch.setattr(get_settings(), "allowed_origins", "http://localhost:5174")
    assert (
        client.post(
            "/api/auth/login", json=body, headers={"Origin": "http://localhost:5174"}
        ).status_code
        == 401
    )


def test_reads_do_not_need_an_origin_and_state_is_never_changed_by_them(client, owner):
    assert (
        client.get("/api/auth/me", headers=EVIL).status_code == 200
    )  # CORS, not CSRF, guards reads


# ---- CORS, headers, caching ---------------------------------------------------------------------
def test_no_cross_origin_reads_are_permitted_by_default(client, owner):
    r = client.options(
        "/api/auth/me",
        headers={**EVIL, "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}
    g = client.get("/api/auth/me", headers=EVIL)
    assert "access-control-allow-origin" not in {k.lower() for k in g.headers}


def test_security_headers_are_on_every_response_and_private_data_is_never_cached(client, owner):
    for path in ("/api/auth/me", "/healthz", "/api/does-not-exist"):
        h = {k.lower(): v for k, v in client.get(path).headers.items()}
        assert h["x-content-type-options"] == "nosniff"
        assert h["referrer-policy"] == "no-referrer"
        assert h["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert h["permissions-policy"].startswith("camera=(self)")
    assert client.get("/api/auth/me").headers["cache-control"] == "no-store"


def test_hsts_only_when_cookies_are_secure(client, monkeypatch):
    assert "strict-transport-security" not in client.get("/healthz").headers
    monkeypatch.setattr(get_settings(), "env", "prod")
    assert "max-age" in client.get("/healthz").headers["strict-transport-security"]


def test_the_portal_csp_we_recommend_forbids_inline_script_and_framing():
    csp = web_security.PORTAL_CSP
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("style-src")[0]
    assert "object-src 'none'" in csp and "frame-ancestors 'none'" in csp


# ---- body limits and resource protection --------------------------------------------------------
def test_oversized_json_bodies_are_refused_by_header_and_while_streaming(client):
    big = b"{" + b'"a":"' + b"x" * (get_settings().max_json_body_bytes + 10) + b'"}'
    r = client.post("/api/auth/login", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "body_too_large"

    def chunks():  # no Content-Length at all: counted as it arrives
        for _ in range(3):
            yield b"x" * (get_settings().max_json_body_bytes // 2)

    r2 = client.post(
        "/api/auth/login", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert r2.status_code == 413


def test_an_oversized_upload_is_refused_before_it_is_stored(client, owner, monkeypatch, db):
    ev = new_event(client)
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 20_000)
    r = upload(client, ev["id"], b"\xff\xd8\xff" + b"0" * 2_000_000)
    assert r.status_code == 413
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar_one() == 0


def test_the_upload_is_refused_cleanly_when_scratch_disk_is_nearly_full(
    client, owner, monkeypatch, db
):
    ev = new_event(client)
    monkeypatch.setattr(
        get_settings(), "scratch_min_free_bytes", 10**18
    )  # "nothing is ever enough"
    r = upload(client, ev["id"], jpeg_bytes(2))
    assert r.status_code == 503
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar_one() == 0


def test_the_coarse_per_ip_ceiling_answers_429_with_retry_after(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_ip_per_minute", 5)
    codes = [client.get("/api/auth/me").status_code for _ in range(8)]
    assert codes[:5] == [401] * 5 and set(codes[5:]) == {429}
    assert client.get("/api/auth/me").headers["retry-after"]


# ---- rate limits --------------------------------------------------------------------------------
def test_repeated_login_failures_are_blocked_consistently_and_recover_later(client, monkeypatch):
    register(client, "victim@example.com")
    c2 = client.__class__(client.app)
    bad = {"email": "victim@example.com", "password": "wrong-password"}
    assert [c2.post("/api/auth/login", json=bad).status_code for _ in range(5)] == [401] * 5
    blocked = c2.post("/api/auth/login", json=bad)
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["code"] == "rate_limited" and body["retry_after_seconds"] >= 1
    assert int(blocked.headers["retry-after"]) >= 1
    # even the RIGHT password is refused while blocked (no oracle) ...
    assert (
        c2.post(
            "/api/auth/login", json={"email": "victim@example.com", "password": PASSWORD}
        ).status_code
        == 429
    )
    # ... and it works again once the window has passed (time is moved, nothing is deleted)
    real = ratelimit.time.time()
    monkeypatch.setattr(ratelimit.time, "time", lambda: real + 3600)
    assert (
        c2.post(
            "/api/auth/login", json={"email": "victim@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_limits_are_shared_between_api_processes_because_they_live_in_the_database(
    client, make_client, monkeypatch
):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"register": "3/3600"})
    codes = []
    for i in range(
        5
    ):  # each client = another "process" with its own cookie jar and no shared memory
        c = make_client()
        r = c.post(
            "/api/auth/register",
            json={"email": f"n{i}@example.com", "password": PASSWORD, "display_name": "N"},
        )
        codes.append(r.status_code)
    assert codes == [201, 201, 201, 429, 429]


def test_concurrent_requests_cannot_slip_past_a_limit(client, session_factory, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"asset.link": "5/60"})
    results: list[bool] = []
    lock = threading.Lock()

    def hit():
        with session_factory() as s:
            try:
                ratelimit.enforce(s, "asset.link", "one-user")
                ok = True
            except ratelimit.RateLimited:
                ok = False
        with lock:
            results.append(ok)

    threads = [threading.Thread(target=hit) for _ in range(30)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 1 <= sum(results) <= 5  # never more than the limit, however they interleave


def test_different_users_do_not_share_a_bucket(client, make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"upload.classic": "2/60"})
    a, b = client, make_client()
    register(a)
    register(b)
    ea, eb = new_event(a), new_event(b)
    assert [upload(a, ea["id"], jpeg_bytes(i)).status_code for i in range(3)] == [201, 201, 429]
    assert upload(b, eb["id"], jpeg_bytes(9)).status_code == 201  # b is unaffected


def test_signed_url_and_download_endpoints_are_rate_limited(client, owner, monkeypatch):
    ev = new_event(client)
    a = upload(client, ev["id"], jpeg_bytes(3)).json()["id"]
    monkeypatch.setattr(
        get_settings(), "rate_limit_overrides", {"asset.file": "2/60", "asset.link": "1/60"}
    )
    assert [client.get(f"/api/assets/{a}/thumb").status_code for _ in range(3)] == [
        404,
        404,
        429,
    ]  # not processed yet
    assert client.get(f"/api/assets/{a}/thumb/link").status_code in (404, 409)
    assert client.get(f"/api/assets/{a}/thumb/link").status_code == 429


def test_rate_limit_counters_store_no_identity(client, db, monkeypatch):
    register(client, "private.person@example.com")
    c2 = client.__class__(client.app)
    c2.post(
        "/api/auth/login",
        json={"email": "private.person@example.com", "password": "bad-password-1"},
    )
    rows = " ".join(r[0] for r in db.execute(text("SELECT bucket FROM rate_limit_counter")))
    assert (
        rows
        and "private.person" not in rows
        and "testclient" not in rows
        and "127.0.0.1" not in rows
    )


def test_expired_counters_are_cleaned_up(client, db, session_factory):
    register(client)
    with session_factory() as s:
        s.execute(text("UPDATE rate_limit_counter SET expires_at = now() - interval '1 hour'"))
        s.commit()
        assert ratelimit.expire_before(s) >= 1
        assert (
            s.execute(
                text("SELECT count(*) FROM rate_limit_counter WHERE expires_at < now()")
            ).scalar_one()
            == 0
        )


# ---- logs and error bodies ----------------------------------------------------------------------
def test_secrets_never_reach_logs_or_error_responses(client, caplog):
    caplog.set_level("DEBUG")
    secret_pw = "hunter2-hunter2-hunter2"
    r = client.post(
        "/api/auth/register",
        json={"email": "log@example.com", "password": secret_pw, "display_name": "L"},
    )
    token = client.cookies.get("afm_session")
    client.post(
        "/api/auth/login", json={"email": "log@example.com", "password": "wrong-wrong-wrong"}
    )
    client.post(
        "/api/auth/password",
        json={"current_password": secret_pw, "new_password": "new-secret-value-1"},
    )
    err = client.post(
        "/api/auth/login", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    blob = caplog.text + r.text + err.text
    for secret in (secret_pw, "wrong-wrong-wrong", "new-secret-value-1", token):
        assert secret not in blob
    assert "Traceback" not in err.text


def test_unhandled_errors_do_not_leak_internals(make_client, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    @app.get("/api/_boom")
    def boom():
        raise RuntimeError("secret-connection-string-postgresql://afm:pw@host/db")

    try:
        r = TestClient(app, raise_server_exceptions=False).get("/api/_boom")
    finally:
        app.router.routes[:] = [
            x for x in app.router.routes if getattr(x, "path", "") != "/api/_boom"
        ]
    assert (
        r.status_code == 500
        and "secret-connection-string" not in r.text
        and "postgresql" not in r.text
    )


def test_guest_photo_requests_and_zip_exports_are_rate_limited(
    client, make_client, owner, process, monkeypatch
):
    from tests.guest_support import add_photo, create_grant, enter

    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    grant = create_grant(client, ev["id"], can_download=True)
    guest = make_client()
    assert enter(guest, grant).status_code == 200
    monkeypatch.setattr(
        get_settings(),
        "rate_limit_overrides",
        {"guest.file": "2/60", "guest.download": "1/60", "export.create": "1/3600"},
    )
    codes = [guest.get(f"/api/guest/assets/{a}/thumb").status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    r = guest.get(f"/api/guest/assets/{a}/thumb")
    assert r.headers["Retry-After"] and r.json()["code"] == "rate_limited"
    assert guest.get(f"/api/guest/assets/{a}/download").status_code == 200
    assert guest.get(f"/api/guest/assets/{a}/download").status_code == 429
    body = {"scope": "all"}
    assert guest.post("/api/guest/exports", json=body).status_code == 202
    assert guest.post("/api/guest/exports", json=body).status_code == 429
    # the photographer's own ZIP requests are limited per user as well
    assert client.post(f"/api/events/{ev['id']}/exports", json={}).status_code == 202
    assert client.post(f"/api/events/{ev['id']}/exports", json={}).status_code == 429


def test_in_development_localhost_and_loopback_ip_are_the_same_origin(client, owner, monkeypatch):
    s = get_settings()
    for origin in ("http://127.0.0.1:5173", "http://localhost:5173"):
        r = client.post("/api/events", json={"name": "Origins"}, headers={"Origin": origin})
        assert r.status_code != 403, origin
    assert (
        client.post(
            "/api/events", json={"name": "x"}, headers={"Origin": "http://evil.example.com"}
        ).status_code
        == 403
    )
    monkeypatch.setattr(s, "env", "prod")  # outside dev nothing is guessed
    monkeypatch.setattr(s, "public_url", "https://photos.example.com")
    assert "http://127.0.0.1:5173" not in web_security.allowed_origins("api.example.com")
