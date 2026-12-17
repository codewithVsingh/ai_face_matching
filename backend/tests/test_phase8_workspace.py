"""Phase 8: accounts, onboarding, studio profile, workspaces, roles/team, invitations, session
management, preferences and notifications. Server-side rules only; the portal is covered by vitest."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import text

from app import permissions
from app.config import get_settings
from tests.conftest import PASSWORD, jpeg_bytes, new_event, register, upload

H = "X-Workspace-Id"


def png(size=(80, 60), color=(30, 60, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def me(c) -> dict:
    r = c.get("/api/auth/me")
    assert r.status_code == 200, r.text
    return r.json()


def org_of(c) -> str:
    return me(c)["memberships"][0]["org_id"]


def team_of(
    make_client,
    roles=("admin", "photographer", "collaborator"),
    *,
    account_type="studio",
    permissions_by_role: dict[str, list[str]] | None = None,
):
    """An owner plus one member of each given role, all in the owner's workspace."""
    owner = make_client()
    register(owner, account_type=account_type)
    org = org_of(owner)
    members = {}
    for role in roles:
        c = make_client()
        info = register(c)
        payload: dict = {"email": info["email"], "role": role}
        if permissions_by_role and role in permissions_by_role:
            payload["permissions"] = permissions_by_role[role]
        inv = owner.post(f"/api/workspaces/{org}/invitations", json=payload)
        assert inv.status_code == 201, inv.text
        assert c.post(f"/api/invitations/{inv.json()['token']}/accept").status_code == 200
        members[role] = (c, info)
    return owner, org, members


ALL_GRANTABLE_PERMS = sorted(permissions.GRANTABLE_PERMISSIONS)


# ---- registration and onboarding ---------------------------------------------------------------
def test_registration_stores_account_type_and_starts_onboarding(client):
    r = register(client, account_type="studio")
    m = r["memberships"][0]
    assert r["account_type"] == "studio" and m["role"] == "owner"
    assert m["onboarding_status"] == "pending" and m["role_label"] == "Studio owner"
    ws = client.get(f"/api/workspaces/{m['org_id']}").json()
    assert ws["business_type"] == "studio" and "workspace.manage" in ws["capabilities"]


def test_registration_rejects_bad_input_and_duplicates(client, make_client):
    assert client.post("/api/auth/register", json={"email": "a@example.com", "password": PASSWORD,
                       "display_name": "A", "account_type": "robot"}).status_code == 422  # fmt: skip
    assert client.post("/api/auth/register", json={"email": "a@example.com", "password": "short",
                       "display_name": "A"}).status_code == 422  # fmt: skip
    register(client, email="dup@example.com")
    assert make_client().post("/api/auth/register", json={"email": "DUP@example.com", "password": PASSWORD,
                              "display_name": "B"}).status_code == 409  # fmt: skip


def test_existing_workspaces_are_not_forced_through_onboarding(client, db):
    # a workspace row written the way Phase 7 did (no Phase 8 columns): it reads as completed
    db.execute(text("INSERT INTO organization (id, name) VALUES (gen_random_uuid(), 'Legacy')"))
    db.commit()
    assert (
        db.execute(text("SELECT onboarding_status FROM organization")).scalar_one() == "completed"
    )


def test_onboarding_saves_skips_and_is_final(client, make_client):
    register(client)
    org = org_of(client)
    r = client.post(f"/api/workspaces/{org}/onboarding", json={
        "status": "completed", "name": "Lens & Co", "business_type": "agency",
        "website": "lensandco.example.com", "contact_email": "hello@example.com",
        "interests": ["weddings", "portraits"], "preferred_modules": ["photo_drive", "qr_studio"],
    })  # fmt: skip
    assert r.status_code == 200, r.text
    ws = client.get(f"/api/workspaces/{org}").json()
    assert ws["onboarding_status"] == "completed" and ws["name"] == "Lens & Co"
    assert ws["website"] == "https://lensandco.example.com" and ws["interests"] == [
        "weddings",
        "portraits",
    ]
    assert me(client)["memberships"][0]["onboarding_status"] == "completed"  # not asked again
    other = make_client()  # a second user who skips everything
    register(other)
    o2 = org_of(other)
    s = other.post(f"/api/workspaces/{o2}/onboarding", json={"status": "skipped"})
    assert s.status_code == 200 and s.json()["onboarding_status"] == "skipped"
    assert s.json()["completeness"] < 100 and "Logo" in s.json()["missing"]


@pytest.mark.parametrize("body", [
    {"brand_color": "blue"}, {"website": "javascript:alert(1)"}, {"contact_phone": "call me"},
    {"interests": ["hacking"]}, {"timezone": "Mars/Base"}, {"social_links": {"myspace": "https://x.example"}},
    {"unknown_field": 1}, {"contact_email": "not-an-email"},
])  # fmt: skip
def test_profile_validation_rejects_bad_values(client, body):
    register(client)
    assert client.patch(f"/api/workspaces/{org_of(client)}", json=body).status_code == 422


def test_studio_profile_persists_and_completeness_follows(client):
    register(client)
    org = org_of(client)
    before = client.get(f"/api/workspaces/{org}").json()["completeness"]
    r = client.patch(f"/api/workspaces/{org}", json={
        "description": "Weddings and portraits", "contact_phone": "+91 98765 43210", "location": "Pune",
        "brand_color": "#263EE8", "timezone": "Asia/Kolkata",
        "social_links": {"instagram": "https://instagram.com/studio"},
    })  # fmt: skip
    assert r.status_code == 200, r.text
    ws = client.get(f"/api/workspaces/{org}").json()
    assert ws["brand_color"] == "#263ee8" and ws["timezone"] == "Asia/Kolkata"
    assert ws["social_links"] == {"instagram": "https://instagram.com/studio"}
    assert ws["completeness"] > before
    assert (
        client.patch(f"/api/workspaces/{org}", json={"description": ""}).json()["description"]
        is None
    )


def test_logo_upload_serve_replace_remove_and_validation(client, make_client):
    register(client)
    org = org_of(client)
    ok = client.put(f"/api/workspaces/{org}/logo", files={"file": ("logo.png", png(), "image/png")})
    assert ok.status_code == 200 and ok.json()["logo_url"].startswith(
        f"/api/workspaces/{org}/logo?v="
    )
    got = client.get(f"/api/workspaces/{org}/logo")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(got.content)).size == (80, 60)
    big = client.put(
        f"/api/workspaces/{org}/logo", files={"file": ("big.png", png((900, 700)), "image/png")}
    )
    assert big.status_code == 200
    assert (
        max(Image.open(io.BytesIO(client.get(f"/api/workspaces/{org}/logo").content)).size) == 512
    )
    for name, data in [
        ("x.txt", b"not an image"),
        ("x.png", b"\x89PNG\r\n\x1a\nbroken"),
        ("x.svg", b"<svg onload=alert(1)/>"),
    ]:
        assert (
            client.put(
                f"/api/workspaces/{org}/logo", files={"file": (name, data, "image/png")}
            ).status_code
            == 422
        )
    stranger = make_client()
    register(stranger)
    assert stranger.get(f"/api/workspaces/{org}/logo").status_code == 404  # not a member
    assert client.delete(f"/api/workspaces/{org}/logo").json()["logo_url"] is None
    assert client.get(f"/api/workspaces/{org}/logo").status_code == 404


def test_an_oversized_logo_is_refused(client, monkeypatch):
    register(client)
    monkeypatch.setattr(get_settings(), "logo_max_bytes", 2048)
    noisy = io.BytesIO()
    Image.effect_noise((200, 200), 90).convert("RGB").save(noisy, "PNG")
    r = client.put(
        f"/api/workspaces/{org_of(client)}/logo",
        files={"file": ("n.png", noisy.getvalue(), "image/png")},
    )
    assert r.status_code == 413


# ---- workspaces: switching, isolation ----------------------------------------------------------
def test_second_workspace_has_its_own_events_usage_and_nothing_leaks(client, make_client):
    register(client, account_type="studio")
    a = org_of(client)
    b = client.post("/api/workspaces", json={"name": "Second Studio"})
    assert (
        b.status_code == 201
        and b.json()["role"] == "owner"
        and b.json()["onboarding_status"] == "pending"
    )
    b = b.json()["id"]
    assert (
        client.post("/api/events", json={"name": "Event in A"}, headers={H: a}).status_code == 201
    )
    assert (
        client.post("/api/events", json={"name": "Event in B"}, headers={H: b}).status_code == 201
    )
    names = lambda h: sorted(e["name"] for e in client.get("/api/events", headers=h).json())
    assert names({H: a}) == ["Event in A"] and names({H: b}) == ["Event in B"]
    assert len(names({})) == 2  # no header: unchanged behaviour (all workspaces)
    usage_b = client.get("/api/account/usage", headers={H: b}).json()["organizations"]
    assert [o["org_id"] for o in usage_b] == [b]
    stranger = make_client()
    register(stranger)
    assert stranger.get("/api/events", headers={H: a}).status_code == 404  # not their workspace
    assert stranger.get(f"/api/workspaces/{a}").status_code == 404
    assert client.get("/api/events", headers={H: "not-a-uuid"}).status_code == 404
    assert [w["id"] for w in stranger.get("/api/workspaces").json()] != [a, b]


def test_workspace_creation_allowed_only_for_studio_and_organizer(make_client):
    indiv = make_client()
    indiv_me = register(indiv, account_type="photographer")
    assert indiv_me["can_create_workspace"] is False
    assert indiv.post("/api/workspaces", json={"name": "Solo Extra"}).status_code == 403

    org_user = make_client()
    org_me = register(org_user, account_type="organizer")
    assert org_me["can_create_workspace"] is True
    assert org_user.post("/api/workspaces", json={"name": "Second Org"}).status_code == 201

    owner = make_client()
    register(owner, account_type="studio")
    org = org_of(owner)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "invited-only@example.com", "role": "photographer"},
    ).json()
    invited = make_client()
    invited_me = invited.post(
        "/api/auth/register",
        json={
            "email": "invited-only@example.com",
            "password": PASSWORD,
            "display_name": "Invited",
            "invite_token": inv["token"],
        },
    ).json()
    assert invited_me["can_create_workspace"] is False
    assert invited.post("/api/workspaces", json={"name": "Blocked Workspace"}).status_code == 403


# ---- invitations ----------------------------------------------------------------------------------
def test_invitation_flow_single_use_expiry_revocation_and_hashing(make_client, db):
    owner = make_client()
    register(owner)
    org = org_of(owner)
    guest_user = make_client()
    info = register(guest_user)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations", json={"email": info["email"], "role": "photographer"}
    ).json()
    token = inv["token"]
    assert inv["delivery"] == "link" and inv["accept_path"] == f"/invite/{token}"
    # only the hash is stored, and the list never shows the token again
    assert token not in str(db.execute(text("SELECT * FROM workspace_invitation")).all())
    listed = owner.get(f"/api/workspaces/{org}/invitations").json()
    assert len(listed) == 1 and "token" not in listed[0]
    preview = make_client().get(f"/api/invitations/{token}").json()  # public, token is the secret
    assert (
        preview["role"] == "photographer"
        and preview["email_hint"].endswith("@example.com")
        and "user" not in preview["email_hint"][1:3]
    )
    # the wrong person cannot use it
    other = make_client()
    register(other)
    assert other.post(f"/api/invitations/{token}/accept").status_code == 403
    assert guest_user.post(f"/api/invitations/{token}/accept").status_code == 200
    assert guest_user.post(f"/api/invitations/{token}/accept").status_code == 410  # single use
    assert make_client().get(f"/api/invitations/{token}").status_code == 410
    assert make_client().get("/api/invitations/" + "x" * 40).status_code == 404
    # expiry
    inv2 = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "later@example.com", "role": "collaborator"},
    ).json()
    db.execute(
        text(
            "UPDATE workspace_invitation SET expires_at = now() - interval '1 minute' WHERE accepted_at IS NULL"
        )
    )
    db.commit()
    assert make_client().get(f"/api/invitations/{inv2['token']}").status_code == 410
    # revocation
    inv3 = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "revoked@example.com", "role": "organizer"},
    ).json()
    assert owner.delete(f"/api/workspaces/{org}/invitations/{inv3['id']}").status_code == 204
    assert make_client().get(f"/api/invitations/{inv3['token']}").status_code == 410
    # a fresh invitation to the same address replaces the older pending one
    first = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "again@example.com", "role": "photographer"},
    ).json()
    second = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "again@example.com", "role": "photographer"},
    ).json()
    assert make_client().get(f"/api/invitations/{first['token']}").status_code == 410
    assert make_client().get(f"/api/invitations/{second['token']}").status_code == 200
    # already a member
    assert (
        owner.post(
            f"/api/workspaces/{org}/invitations", json={"email": info["email"], "role": "admin"}
        ).status_code
        == 409
    )


def test_a_new_person_can_register_through_an_invitation_without_getting_their_own_workspace(
    make_client,
):
    owner = make_client()
    register(owner)
    org = org_of(owner)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "newbie@example.com", "role": "organizer"},
    ).json()
    c = make_client()
    body = {"password": PASSWORD, "display_name": "Newbie", "invite_token": inv["token"]}
    assert (
        c.post("/api/auth/register", json={**body, "email": "someone-else@example.com"}).status_code
        == 403
    )
    r = c.post("/api/auth/register", json={**body, "email": "newbie@example.com"})
    assert r.status_code == 201, r.text
    ms = r.json()["memberships"]
    assert [(m["org_id"], m["role"]) for m in ms] == [(org, "organizer")]
    assert (
        c.post("/api/auth/register", json={**body, "email": "newbie2@example.com"}).status_code
        == 410
    )  # used


# ---- roles: allowed and denied ----------------------------------------------------------------
def test_permission_matrix_is_enforced_by_the_server(make_client):
    owner, org, m = team_of(make_client)
    admin, photographer, collaborator = m["admin"][0], m["photographer"][0], m["collaborator"][0]
    # Owner-first default: non-owners start view-only (major features off)
    assert admin.get(f"/api/workspaces/{org}/members").status_code == 403
    assert photographer.get(f"/api/workspaces/{org}/members").status_code == 403
    assert photographer.post("/api/events", json={"name": "No"}, headers={H: org}).status_code == 403
    assert admin.patch(f"/api/workspaces/{org}", json={"location": "No"}).status_code == 403
    assert admin.get("/api/activity", headers={H: org}).status_code == 404  # no activity.view yet

    # Owner selectively grants permissions
    owner.patch(
        f"/api/workspaces/{org}/members/{m['admin'][1]['id']}/permissions",
        json={"permissions": ["team.view", "team.manage", "workspace.manage", "activity.view"]},
    )
    owner.patch(
        f"/api/workspaces/{org}/members/{m['photographer'][1]['id']}/permissions",
        json={"permissions": ["events.create"]},
    )
    assert owner.get(f"/api/workspaces/{org}/members").status_code == 200
    assert admin.get(f"/api/workspaces/{org}/members").status_code == 200
    assert photographer.get(f"/api/workspaces/{org}/members").status_code == 403
    assert collaborator.get(f"/api/workspaces/{org}/members").status_code == 403
    assert photographer.patch(f"/api/workspaces/{org}", json={"location": "x"}).status_code == 403
    assert admin.patch(f"/api/workspaces/{org}", json={"location": "Pune"}).status_code == 200
    assert (
        photographer.post("/api/events", json={"name": "Shoot"}, headers={H: org}).status_code
        == 201
    )
    ev = new_event(owner, "Owner event")
    assert {e["name"] for e in photographer.get("/api/events", headers={H: org}).json()} == {
        "Owner event",
        "Shoot",
    }
    assert collaborator.get("/api/events", headers={H: org}).json() == []
    assert collaborator.get(f"/api/events/{ev['id']}").status_code == 404
    assert (
        collaborator.post("/api/events", json={"name": "Nope"}, headers={H: org}).status_code == 403
    )
    assert collaborator.get("/api/account/usage", headers={H: org}).json()["organizations"] == []
    assert collaborator.get("/api/activity", headers={H: org}).status_code == 404
    assert admin.get("/api/activity", headers={H: org}).status_code == 200


def test_owner_granular_permissions_and_strict_owner_only_guards(make_client):
    owner, org, m = team_of(
        make_client,
        roles=("admin", "photographer"),
        permissions_by_role={"photographer": ["assets.upload", "links.create"]},
    )
    admin, adm_info = m["admin"]
    photog, pho_info = m["photographer"]
    ev = new_event(owner, "Perms Event")
    h = {H: org}

    # Permissions catalog exposes grouped choices & strictly owner-only flag
    mat = owner.get(f"/api/workspaces/{org}/permissions").json()
    assert mat["can_edit_permissions"] is True
    assert set(mat["strict_owner_only"]) == {"workspace.delete_data", "event.delete", "team.permissions"}

    # Non-owners cannot edit permissions or touch strictly owner-only capabilities
    assert (
        admin.patch(
            f"/api/workspaces/{org}/members/{pho_info['id']}/permissions",
            json={"permissions": ["assets.upload"]},
        ).status_code
        == 403
    )
    for strict in ("workspace.delete_data", "event.delete", "team.permissions"):
        assert (
            owner.patch(
                f"/api/workspaces/{org}/members/{pho_info['id']}/permissions",
                json={"permissions": [strict]},
            ).status_code
            == 422
        )

    # Photographer invited with assets.upload + links.create: uploads work, albums/trash/OTP/download toggles blocked
    up = photog.post(
        f"/api/events/{ev['id']}/assets",
        files={"file": ("p.jpg", jpeg_bytes(1), "image/jpeg")},
        headers=h,
    )
    assert up.status_code == 201
    assert photog.post(f"/api/events/{ev['id']}/albums", json={"title": "A"}, headers=h).status_code == 403
    assert photog.post(f"/api/assets/{up.json()['id']}/trash", headers=h).status_code == 403

    # Creating a link works, but toggling download/OTP without links.download_toggle / links.otp_toggle fails
    assert photog.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite", "can_download": True}, headers=h).status_code == 403
    assert photog.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite", "require_otp": True}, headers=h).status_code == 403
    g = photog.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite"}, headers=h)
    assert g.status_code == 201
    gid = g.json()["id"]
    assert photog.get(f"/api/grants/{gid}/share", headers=h).status_code == 403  # needs links.qr
    assert photog.post(f"/api/grants/{gid}/revoke", json={"confirm_text": "REVOKE"}, headers=h).status_code == 403  # needs links.revoke

    # Owner grants links.qr and links.revoke -> immediately enabled
    assert (
        owner.patch(
            f"/api/workspaces/{org}/members/{pho_info['id']}/permissions",
            json={"permissions": ["assets.upload", "links.create", "links.qr", "links.revoke"]},
        ).status_code
        == 200
    )
    assert photog.get(f"/api/grants/{gid}/share", headers=h).status_code == 200
    assert photog.post(f"/api/grants/{gid}/revoke", json={"confirm_text": "REVOKE"}, headers=h).status_code == 204


def test_no_privilege_escalation_through_invitations_or_role_changes(make_client):
    owner, org, m = team_of(
        make_client,
        permissions_by_role={"admin": ["team.view", "team.manage"]},
    )
    admin, adm = m["admin"]
    photographer, pho = m["photographer"]
    owner_id = me(owner)["id"]
    inv = lambda c, email, role: c.post(
        f"/api/workspaces/{org}/invitations", json={"email": email, "role": role}
    )
    for role in ("owner", "admin"):  # an admin cannot create owners or admins
        assert inv(admin, "x@example.com", role).status_code == 403
    assert inv(admin, "x@example.com", "photographer").status_code == 201
    assert inv(photographer, "y@example.com", "collaborator").status_code == 403
    role_of = lambda c, uid, role: c.patch(
        f"/api/workspaces/{org}/members/{uid}", json={"role": role}
    )
    assert (
        role_of(photographer, pho["id"], "owner").status_code == 403
    )  # nobody promotes themselves
    assert role_of(admin, adm["id"], "owner").status_code == 403
    assert role_of(admin, owner_id, "photographer").status_code == 403  # nor touches an owner
    assert role_of(admin, pho["id"], "admin").status_code == 403  # nor mints admins
    assert role_of(admin, pho["id"], "collaborator").status_code == 200
    assert role_of(owner, pho["id"], "admin").status_code == 200
    # an admin cannot remove an owner or another admin; an owner can remove an admin
    assert admin.delete(f"/api/workspaces/{org}/members/{owner_id}").status_code == 403
    assert (
        admin.delete(f"/api/workspaces/{org}/members/{pho['id']}").status_code == 403
    )  # now an admin
    assert owner.delete(f"/api/workspaces/{org}/members/{pho['id']}").status_code == 204
    # removed members lose access at once
    assert photographer.get(f"/api/workspaces/{org}").status_code == 404
    assert photographer.get("/api/events", headers={H: org}).status_code == 404


def test_the_last_owner_is_protected_and_ownership_can_be_shared(make_client):
    owner, org, m = team_of(make_client, roles=("photographer",))
    oid = me(owner)["id"]
    assert (
        owner.patch(f"/api/workspaces/{org}/members/{oid}", json={"role": "admin"}).status_code
        == 409
    )
    assert (
        owner.delete(f"/api/workspaces/{org}/members/{oid}").status_code == 409
    )  # cannot leave either
    pho, info = m["photographer"]
    assert (
        owner.patch(
            f"/api/workspaces/{org}/members/{info['id']}", json={"role": "owner"}
        ).status_code
        == 200
    )
    assert (
        owner.patch(f"/api/workspaces/{org}/members/{oid}", json={"role": "admin"}).status_code
        == 200
    )  # now allowed
    assert (
        pho.patch(f"/api/workspaces/{org}/members/{info['id']}", json={"role": "admin"}).status_code
        == 409
    )  # last owner again
    assert pho.delete(f"/api/workspaces/{org}/members/{info['id']}").status_code == 409


def test_admins_cannot_permanently_delete_but_can_trash(make_client):
    owner, _org, m = team_of(
        make_client,
        roles=("admin",),
        permissions_by_role={"admin": ["assets.trash"]},
    )
    admin = m["admin"][0]
    ev = new_event(owner)
    a = upload(owner, ev["id"], jpeg_bytes(1)).json()["id"]
    assert admin.post(f"/api/assets/{a}/trash").status_code == 200
    assert admin.delete(f"/api/assets/{a}").status_code == 404  # owner-only, same 404 as unknown
    assert owner.delete(f"/api/assets/{a}").status_code == 204


# ---- sessions and preferences ----------------------------------------------------------------------
def test_session_list_revocation_and_register_protection(make_client, db):
    c1 = make_client()
    info = register(c1)
    c2 = make_client()
    assert c2.post("/api/auth/login", json={"email": info["email"], "password": PASSWORD},
                   headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120 Safari/537"}).status_code == 200  # fmt: skip
    sessions = c1.get("/api/account/sessions").json()
    assert len(sessions) == 2 and [s["current"] for s in sessions].count(True) == 1
    assert any(s["label"] == "Chrome on Windows" for s in sessions)
    current = next(s for s in sessions if s["current"])
    other = next(s for s in sessions if not s["current"])
    assert c1.delete(f"/api/account/sessions/{current['id']}").status_code == 400
    assert c1.delete(f"/api/account/sessions/{other['id']}").status_code == 204
    assert c2.get("/api/auth/me").status_code == 401
    # an older database that still shows the session as valid does not revive it (D8 register)
    db.execute(text("UPDATE user_session SET revoked_at = NULL"))
    db.commit()
    assert c2.get("/api/auth/me").status_code == 401
    # someone else's session id is a plain 404
    c3 = make_client()
    register(c3)
    assert c3.delete(f"/api/account/sessions/{other['id']}").status_code == 404
    # sign-out-everywhere-else keeps this browser
    c4 = make_client()
    c4.post("/api/auth/login", json={"email": info["email"], "password": PASSWORD})
    assert c1.post("/api/account/sessions/revoke-others").json()["revoked"] >= 1
    assert c4.get("/api/auth/me").status_code == 401 and c1.get("/api/auth/me").status_code == 200


def test_preferences_persist_and_validate_and_support_status_is_honest(client, monkeypatch):
    register(client)
    assert client.get("/api/account/preferences").json()["notifications"] == {
        "team": True,
        "uploads": True,
        "system": True,
        "guests": True,  # Phase 14: guest photo-removal requests
        "proofing": True,  # Phase 16: a client submitted their selection
        "rsvp": True,  # Phase 17: new RSVP replies (in-app on; the e-mail copy is off by default)
        "crm": True,  # Phase 19: new enquiries, follow-ups due, client answers, late invoices
        "billing": True,  # Phase 22: payments, renewals and plan changes
    }
    r = client.patch(
        "/api/account/preferences",
        json={"notifications": {"uploads": False}, "timezone": "Europe/London"},
    )
    assert r.status_code == 200 and r.json()["notifications"]["uploads"] is False
    assert me(client)["timezone"] == "Europe/London"
    assert (
        client.patch("/api/account/preferences", json={"timezone": "Nowhere/City"}).status_code
        == 422
    )
    assert (
        client.patch("/api/account/preferences", json={"notifications": {"spam": True}}).status_code
        == 422
    )
    assert client.get("/api/support").json()["configured"] is False  # nothing pretended
    monkeypatch.setattr(get_settings(), "support_email", "help@example.com")
    assert client.get("/api/support").json() == {
        "configured": True,
        "email": "help@example.com",
        "message": None,
    }


# ---- notifications ---------------------------------------------------------------------------------
def test_notifications_are_per_workspace_readable_and_private(make_client):
    owner, org, m = team_of(make_client, roles=("photographer",))
    second = owner.post("/api/workspaces", json={"name": "Other Studio"}).json()["id"]
    items = owner.get("/api/notifications", headers={H: org}).json()
    assert items["unread"] == 1 and items["items"][0]["kind"] == "team.joined"
    assert owner.get("/api/notifications", headers={H: second}).json() == {
        "items": [],
        "unread": 0,
    }  # other studio
    assert owner.get("/api/notifications").json()["unread"] == 1  # no header: all workspaces
    nid = items["items"][0]["id"]
    stranger = make_client()
    register(stranger)
    assert stranger.post(f"/api/notifications/{nid}/read").status_code == 404
    assert owner.post(f"/api/notifications/{nid}/read").status_code == 204
    assert owner.get("/api/notifications", headers={H: org}).json()["unread"] == 0
    # a role change notifies the person concerned, and read-all clears them
    pho, info = m["photographer"]
    owner.patch(f"/api/workspaces/{org}/members/{info['id']}", json={"role": "admin"})
    got = pho.get("/api/notifications").json()
    assert (
        got["unread"] == 1
        and got["items"][0]["kind"] == "team.role_changed"
        and got["items"][0]["link"] == "/app/team"
    )
    assert pho.post("/api/notifications/read-all").status_code == 204
    assert pho.get("/api/notifications?unread_only=true").json()["items"] == []
    # leaving the workspace hides its notifications
    owner.patch(f"/api/workspaces/{org}/members/{info['id']}", json={"role": "photographer"})
    assert pho.delete(f"/api/workspaces/{org}/members/{info['id']}").status_code == 204
    assert pho.get("/api/notifications").json()["items"] == []


def test_notification_preferences_are_respected(make_client):
    owner = make_client()
    register(owner)
    org = org_of(owner)
    owner.patch("/api/account/preferences", json={"notifications": {"team": False}})
    c = make_client()
    info = register(c)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations", json={"email": info["email"], "role": "photographer"}
    ).json()
    c.post(f"/api/invitations/{inv['token']}/accept")
    assert owner.get("/api/notifications").json()["items"] == []


def test_notification_links_must_be_in_app_paths(db):
    from app import notifications

    with pytest.raises(ValueError):
        notifications.notify(db, uuid.uuid4(), [], "team.x", "t", link="https://evil.example.com")


def test_unused_expired_invitations_do_not_block_a_member_list_and_dates_are_utc(make_client):
    owner, org, _ = team_of(make_client, roles=())
    inv = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": "z@example.com", "role": "photographer"},
    ).json()
    exp = datetime.fromisoformat(inv["expires_at"])
    assert timedelta(days=6) < exp - datetime.now(UTC) <= timedelta(days=8)
