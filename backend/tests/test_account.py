import uuid

from sqlalchemy import select, text

from app.models import ExportJob, Membership
from tests.conftest import PASSWORD, jpeg_bytes, new_event, register, upload


def test_account_endpoints_require_authentication(client):
    assert client.get("/api/account/usage").status_code == 401
    assert client.patch("/api/auth/me", json={"display_name": "Changed"}).status_code == 401
    assert (
        client.post(
            "/api/auth/password",
            json={
                "current_password": PASSWORD,
                "new_password": "a new secure password",
            },
        ).status_code
        == 401
    )


def test_profile_changes_only_current_users_name(client, make_client):
    me = register(client)
    other = make_client()
    other_me = register(other)
    response = client.patch("/api/auth/me", json={"display_name": "  Asha Rao  "})
    assert response.status_code == 200
    assert response.json()["display_name"] == "Asha Rao"
    assert response.json()["email"] == me["email"]
    assert other.get("/api/auth/me").json()["display_name"] == other_me["display_name"]
    assert client.patch("/api/auth/me", json={"display_name": " "}).status_code == 422
    assert (
        client.patch(
            "/api/auth/me",
            json={
                "display_name": "Asha",
                "memberships": [{"role": "owner"}],
            },
        ).status_code
        == 422
    )


def test_password_change_requires_current_password_and_revokes_other_sessions(client, make_client):
    me = register(client)
    other_session = make_client()
    other_session.post("/api/auth/login", json={"email": me["email"], "password": PASSWORD})
    body = {"current_password": "wrong", "new_password": "a different strong password"}
    assert client.post("/api/auth/password", json=body).status_code == 400
    assert other_session.get("/api/auth/me").status_code == 200
    body["current_password"] = PASSWORD
    assert client.post("/api/auth/password", json=body).status_code == 204
    assert client.get("/api/auth/me").status_code == 200
    assert other_session.get("/api/auth/me").status_code == 401
    fresh = make_client()
    assert (
        fresh.post("/api/auth/login", json={"email": me["email"], "password": PASSWORD}).status_code
        == 401
    )
    assert (
        fresh.post(
            "/api/auth/login", json={"email": me["email"], "password": body["new_password"]}
        ).status_code
        == 200
    )


def test_password_validation_throttling_and_no_secrets_in_audit(client, owner, db):
    assert (
        client.post(
            "/api/auth/password", json={"current_password": PASSWORD, "new_password": "short"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/auth/password", json={"current_password": PASSWORD, "new_password": PASSWORD}
        ).status_code
        == 422
    )
    for _ in range(5):
        assert (
            client.post(
                "/api/auth/password",
                json={"current_password": "incorrect", "new_password": "new words for password"},
            ).status_code
            == 400
        )
    assert (
        client.post(
            "/api/auth/password",
            json={"current_password": PASSWORD, "new_password": "new words for password"},
        ).status_code
        == 429
    )
    assert not db.execute(
        text("SELECT count(*) FROM audit_event WHERE meta::text LIKE '%incorrect%'")
    ).scalar()


def test_storage_counts_actual_files_and_derivatives_without_other_tenants(
    client, make_client, db, process
):
    me = register(client)
    event = new_event(client)
    data = jpeg_bytes(90)
    assert upload(client, event["id"], data).status_code == 201
    process()
    outsider = make_client()
    register(outsider)
    upload(outsider, new_event(outsider)["id"], jpeg_bytes(91))
    response = client.get("/api/account/usage")
    assert response.status_code == 200
    row = response.json()["organizations"][0]
    assert row["org_id"] == me["memberships"][0]["org_id"]
    assert row["original_bytes"] == len(data)
    assert row["preview_bytes"] > 0 and row["thumbnail_bytes"] > 0
    assert row["event_count"] == 1 and row["photo_count"] == 1
    expected = db.execute(
        text("SELECT sum(byte_size) FROM storage_object WHERE org_id=:oid"), {"oid": row["org_id"]}
    ).scalar()
    assert row["total_bytes"] == response.json()["total_bytes"] == expected


def test_usage_deduplicates_shared_membership_and_includes_tracked_zips(client, make_client, db):
    me = register(client)
    event = new_event(client)
    photo = upload(client, event["id"], jpeg_bytes(92)).json()
    colleague = make_client()
    colleague_me = register(colleague)
    db.add(
        Membership(
            org_id=uuid.UUID(me["memberships"][0]["org_id"]),
            user_id=uuid.UUID(colleague_me["id"]),
            role="photographer",
        )
    )
    db.add(
        ExportJob(
            org_id=uuid.UUID(event["org_id"]),
            event_id=uuid.UUID(event["id"]),
            user_id=uuid.UUID(me["id"]),
            scope="event",
            quality="web",
            state="ready",
            byte_size=200,
            storage_key="qa/test.zip",
            expires_at="2030-01-01T00:00:00+00:00",
        )
    )
    db.commit()
    mine = client.get("/api/account/usage").json()
    theirs = colleague.get("/api/account/usage").json()
    assert mine["total_bytes"] == photo["byte_size"] + 200
    assert theirs["total_bytes"] == mine["total_bytes"]
    assert len(theirs["organizations"]) == 2
    assert db.scalar(select(Membership).where(Membership.user_id == uuid.UUID(colleague_me["id"])))
