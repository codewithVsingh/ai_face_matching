from sqlalchemy import text

from app.security import token_hash
from tests.conftest import PASSWORD, register


def test_register_logs_in_and_creates_an_owned_organization(client):
    me = register(client, "Alice@Example.com", org_name="Alice Studio")
    assert me["email"] == "alice@example.com"  # normalised
    assert [(m["org_name"], m["role"]) for m in me["memberships"]] == [("Alice Studio", "owner")]
    assert client.get("/api/auth/me").json()["email"] == "alice@example.com"


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/events").status_code == 401
    assert client.post("/api/events", json={"name": "x"}).status_code == 401


def test_duplicate_email_is_rejected_case_insensitively(client, make_client):
    register(client, "dup@example.com")
    r = make_client().post(
        "/api/auth/register",
        json={"email": "DUP@example.com", "password": PASSWORD, "display_name": "x"},
    )
    assert r.status_code == 409


def test_short_password_is_rejected(client):
    r = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "password": "short", "display_name": "A"},
    )
    assert r.status_code == 422


def test_password_and_session_token_are_never_stored_in_clear(client, db):
    register(client, "safe@example.com")
    pw_hash = db.execute(text("SELECT password_hash FROM app_user")).scalar()
    assert pw_hash.startswith("$argon2id$") and PASSWORD not in pw_hash
    cookie = client.cookies.get("afm_session")
    stored = db.execute(text("SELECT token_hash FROM user_session")).scalar()
    assert cookie and stored == token_hash(cookie) and stored != cookie


def test_session_cookie_is_httponly_samesite(client):
    r = client.post(
        "/api/auth/register",
        json={"email": "c@example.com", "password": PASSWORD, "display_name": "C"},
    )
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header


def test_login_logout_roundtrip(client, make_client):
    register(client, "bob@example.com")
    other = make_client()
    assert (
        other.post(
            "/api/auth/login", json={"email": "bob@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )
    assert other.get("/api/auth/me").status_code == 200
    assert other.post("/api/auth/logout").status_code == 204
    assert other.get("/api/auth/me").status_code == 401  # session revoked server-side


def test_revoked_cookie_cannot_be_replayed(client, make_client):
    register(client, "carol@example.com")
    stolen = client.cookies.get("afm_session")
    client.post("/api/auth/logout")
    attacker = make_client()
    attacker.cookies.set("afm_session", stolen)
    assert attacker.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_user_look_identical(client, make_client):
    register(client, "dave@example.com")
    c = make_client()
    wrong = c.post("/api/auth/login", json={"email": "dave@example.com", "password": "x" * 12})
    unknown = c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x" * 12})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_brute_force_is_throttled(client, make_client):
    register(client, "erin@example.com")
    c = make_client()
    for _ in range(5):
        assert (
            c.post(
                "/api/auth/login", json={"email": "erin@example.com", "password": "bad-password!"}
            ).status_code
            == 401
        )
    # even the CORRECT password is refused while locked out
    assert (
        c.post(
            "/api/auth/login", json={"email": "erin@example.com", "password": PASSWORD}
        ).status_code
        == 429
    )


def test_failed_logins_are_audited_without_secrets(client, make_client, db):
    register(client, "fay@example.com")
    make_client().post(
        "/api/auth/login", json={"email": "fay@example.com", "password": "bad-password!"}
    )
    row = db.execute(
        text("SELECT action, decision, meta FROM audit_event WHERE action='user.login'")
    ).one()
    assert row.decision == "deny" and "bad-password" not in str(row.meta)
