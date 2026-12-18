"""Guest links, sessions and the authorization boundary around them (research P15, P16 groundwork).

Negative tests matter most here: an outsider must never learn that an event/photo exists, and a
revoked/expired/hidden/out-of-scope photo must be unreachable on EVERY route."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.config import get_settings
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter, sha

ALLOWED_ASSET_KEYS = {
    "id",
    "album_id",
    "width",
    "height",
    "captured_at",
    "thumb_url",
    "preview_url",
    "download_url",
    "favorite",
}


def _album(client, event_id: str, title: str = "Ceremony") -> str:
    r = client.post(f"/api/events/{event_id}/albums", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _guest(make_client, grant, password=None):
    g = make_client()
    r = enter(g, grant, password)
    assert r.status_code == 200, r.text
    return g


# ---- entry & what a guest sees -------------------------------------------------------------
def test_invite_link_opens_a_gallery_with_only_what_guests_may_know(
    client, owner, make_client, process
):
    ev = new_event(client)
    ready = add_photo(client, ev["id"], [0])
    process()
    add_photo(client, ev["id"], [1])  # uploaded but NOT processed yet -> must not be listed
    grant = create_grant(client, ev["id"], label="Bride's family")

    g = make_client()
    r = enter(g, grant)
    assert r.status_code == 200
    body = r.json()
    assert body["event"]["name"] == "Wedding" and body["can_download"] is False
    assert "afm_guest" in r.headers["set-cookie"]

    page = g.get("/api/guest/assets").json()
    assert [a["id"] for a in page["items"]] == [ready] and page["total"] == 1
    assert set(page["items"][0]) == ALLOWED_ASSET_KEYS  # no filename, hash, face counts, ...
    assert g.get(page["items"][0]["thumb_url"]).status_code == 200
    preview = g.get(page["items"][0]["preview_url"])
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/jpeg"
    assert preview.headers["cache-control"] == "private, no-store"


def test_guest_cookie_is_httponly_lax_and_scoped_to_the_guest_api(
    client, owner, make_client, process
):
    ev = new_event(client)
    r = enter(make_client(), create_grant(client, ev["id"]))
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/api/guest" in cookie


def test_secrets_are_stored_only_as_hashes(client, owner, make_client, db):
    ev = new_event(client)
    grant = create_grant(client, ev["id"], kind="password", password="hunter2-hunter2")
    g = make_client()
    assert enter(g, grant, "hunter2-hunter2").status_code == 200
    session_token = g.cookies.get("afm_guest", path="/api/guest")

    dump = "".join(
        r[0]
        for t in ("access_grant", "guest_session", "audit_event")
        for r in db.execute(text(f"SELECT row_to_json(x)::text FROM {t} x"))
    )
    assert grant["token"] not in dump and session_token not in dump
    assert "hunter2" not in dump
    assert sha(grant["token"]) in dump and sha(session_token) in dump


def test_the_token_is_shown_once_and_never_listed_again(client, owner):
    ev = new_event(client)
    grant = create_grant(client, ev["id"])
    assert grant["token"] and grant["url"].endswith(f"/g/{grant['token']}")
    listed = client.get(f"/api/events/{ev['id']}/grants").json()
    assert [g["id"] for g in listed] == [grant["id"]]
    assert grant["token"] not in str(listed) and "token" not in listed[0]


def test_unknown_revoked_and_expired_links_are_indistinguishable(client, owner, make_client, db):
    ev = new_event(client)
    revoked = create_grant(client, ev["id"])
    assert client.post(f"/api/grants/{revoked['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    expired = create_grant(client, ev["id"])
    db.execute(
        text("UPDATE access_grant SET expires_at = now() - interval '1 minute' WHERE id = :i"),
        {"i": expired["id"]},
    )
    db.commit()

    answers = {
        (r.status_code, r.text)
        for r in (
            enter(make_client(), revoked),
            enter(make_client(), expired),
            enter(make_client(), "x" * 43),
        )
    }
    assert len(answers) == 1 and answers.pop()[0] == 404


def test_revoking_a_link_cuts_off_sessions_immediately_and_deletes_their_data(
    client, owner, make_client, process, db
):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    grant = create_grant(client, ev["id"])
    g = _guest(make_client, grant)
    assert g.put(f"/api/guest/favorites/{a}").status_code == 204
    assert g.get("/api/guest/assets").status_code == 200

    assert client.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    for url in ("/api/guest/session", "/api/guest/assets", f"/api/guest/assets/{a}/thumb"):
        assert g.get(url).status_code == 401, url
    assert enter(make_client(), grant).status_code == 404
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar() == 0


def test_a_revoked_grant_stops_sessions_even_if_nothing_else_was_updated(
    client, owner, make_client, db
):
    """Defence in depth: every request re-reads the grant, it does not trust the session row."""
    ev = new_event(client)
    g = _guest(make_client, create_grant(client, ev["id"]))
    assert g.get("/api/guest/session").status_code == 200
    db.execute(text("UPDATE access_grant SET revoked_at = now()"))  # session rows untouched
    db.commit()
    assert g.get("/api/guest/session").status_code == 401


def test_a_grant_that_expires_ends_the_sessions_it_created(client, owner, make_client, db):
    ev = new_event(client)
    grant = create_grant(
        client, ev["id"], expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat()
    )
    g = _guest(make_client, grant)
    assert g.get("/api/guest/session").status_code == 200
    db.execute(text("UPDATE access_grant SET expires_at = now() - interval '1 second'"))
    db.commit()
    assert g.get("/api/guest/session").status_code == 401


def test_a_session_never_outlives_its_grant(client, owner, make_client):
    ev = new_event(client)
    soon = datetime.now(UTC) + timedelta(minutes=30)
    s = _guest(make_client, create_grant(client, ev["id"], expires_at=soon.isoformat()))
    expires = datetime.fromisoformat(s.get("/api/guest/session").json()["expires_at"])
    assert expires <= soon + timedelta(seconds=1)


def test_expired_guest_session_is_rejected(client, owner, make_client, db):
    ev = new_event(client)
    g = _guest(make_client, create_grant(client, ev["id"]))
    db.execute(text("UPDATE guest_session SET expires_at = now() - interval '1 second'"))
    db.commit()
    assert g.get("/api/guest/session").status_code == 401


def test_archived_events_close_to_guests(client, owner, make_client):
    ev = new_event(client)
    grant = create_grant(client, ev["id"])
    g = _guest(make_client, grant)
    assert client.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    assert g.get("/api/guest/assets").status_code == 401
    assert enter(make_client(), grant).status_code == 404
    assert client.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite"}).status_code == 409


# ---- password links ---------------------------------------------------------------------------
def test_password_links_need_the_password(client, owner, make_client):
    ev = new_event(client)
    grant = create_grant(client, ev["id"], kind="password", password="correct-horse")

    g = make_client()
    r = enter(g, grant)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "password_required"
    r = enter(g, grant, "wrong-password")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "wrong_password"
    assert "afm_guest" not in r.headers.get("set-cookie", "")
    assert g.get("/api/guest/session").status_code == 401  # nothing was granted
    assert enter(g, grant, "correct-horse").status_code == 200


def test_guessing_a_link_password_gets_locked_out(client, owner, make_client):
    ev = new_event(client)
    grant = create_grant(client, ev["id"], kind="password", password="correct-horse")
    codes = [enter(make_client(), grant, f"guess-{i:03d}").status_code for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]
    assert enter(make_client(), grant, "correct-horse").status_code == 429  # even the right one


def test_probing_random_links_is_rate_limited(client, owner, make_client):
    codes = [enter(make_client(), f"{i:043d}").status_code for i in range(22)]
    assert codes[:20] == [404] * 20 and codes[20:] == [429, 429]


# ---- scoping: events, albums, hidden photos -----------------------------------------------
def test_album_scoped_link_sees_only_that_album(client, owner, make_client, process):
    ev = new_event(client)
    ceremony, party = _album(client, ev["id"], "Ceremony"), _album(client, ev["id"], "Party")
    a = add_photo(client, ev["id"], [0], album_id=ceremony)
    b = add_photo(client, ev["id"], [0], album_id=party)
    c = add_photo(client, ev["id"], [0])  # no album at all
    process()

    g = _guest(make_client, create_grant(client, ev["id"], album_id=ceremony))
    assert [x["id"] for x in g.get("/api/guest/assets").json()["items"]] == [a]
    assert g.get(f"/api/guest/assets?album_id={party}").json()["total"] == 0
    assert [x["id"] for x in g.get("/api/guest/albums").json()] == [ceremony]
    for other in (b, c):
        assert g.get(f"/api/guest/assets/{other}/thumb").status_code == 404
        assert g.get(f"/api/guest/assets/{other}/preview").status_code == 404
        assert g.put(f"/api/guest/favorites/{other}").status_code == 404


def test_whole_event_link_lists_albums_with_visible_counts(client, owner, make_client, process):
    ev = new_event(client)
    ceremony = _album(client, ev["id"])
    add_photo(client, ev["id"], [0], album_id=ceremony)
    hidden = add_photo(client, ev["id"], [0], album_id=ceremony)
    process()
    client.patch(f"/api/assets/{hidden}", json={"hidden": True})
    g = _guest(make_client, create_grant(client, ev["id"]))
    albums = g.get("/api/guest/albums").json()
    assert [(a["id"], a["title"], a["photo_count"]) for a in albums] == [(ceremony, "Ceremony", 1)]
    assert albums[0]["cover_url"].startswith("/api/guest/assets/")  # a visible photo, never the hidden one


def test_hidden_photos_disappear_everywhere_for_guests(client, owner, make_client, process):
    ev = new_event(client)
    keep, hide = add_photo(client, ev["id"], [0]), add_photo(client, ev["id"], [0])
    process()
    g = _guest(make_client, create_grant(client, ev["id"]))
    assert g.put(f"/api/guest/favorites/{hide}").status_code == 204

    r = client.patch(f"/api/assets/{hide}", json={"hidden": True})
    assert r.status_code == 200 and r.json()["hidden"] is True
    assert [x["id"] for x in g.get("/api/guest/assets").json()["items"]] == [keep]
    assert g.get("/api/guest/favorites").json()["total"] == 0
    for kind in ("thumb", "preview", "download"):
        assert g.get(f"/api/guest/assets/{hide}/{kind}").status_code == 404
    assert g.put(f"/api/guest/favorites/{hide}").status_code == 404

    client.patch(f"/api/assets/{hide}", json={"hidden": False})  # and back again
    assert g.get(f"/api/guest/assets/{hide}/thumb").status_code == 200


def test_a_guest_cannot_reach_photos_of_another_event(client, owner, make_client, process):
    ev_a, ev_b = new_event(client, "A"), new_event(client, "B")
    a, b = add_photo(client, ev_a["id"], [0]), add_photo(client, ev_b["id"], [0])
    process()
    g = _guest(make_client, create_grant(client, ev_a["id"]))
    assert [x["id"] for x in g.get("/api/guest/assets").json()["items"]] == [a]
    for kind in ("thumb", "preview", "download"):
        assert g.get(f"/api/guest/assets/{b}/{kind}").status_code in (403, 404)
    assert g.put(f"/api/guest/favorites/{b}").status_code == 404
    assert g.get(f"/api/guest/assets?album_id={b}").json()["total"] == 0


def test_unknown_ids_and_junk_get_the_same_404_as_forbidden_ones(
    client, owner, make_client, process
):
    ev = new_event(client)
    g = _guest(make_client, create_grant(client, ev["id"]))
    r = g.get("/api/guest/assets/00000000-0000-4000-8000-000000000000/thumb")
    assert r.status_code == 404
    assert g.get("/api/guest/assets/not-a-uuid/thumb").status_code == 422


def test_guests_get_derivatives_only_never_the_original(client, owner, make_client, process):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    g = _guest(make_client, create_grant(client, ev["id"], can_download=True))
    assert g.get(f"/api/guest/assets/{a}/original").status_code in (404, 422)


# ---- cookies and roles are separate worlds ---------------------------------------------------
def test_guest_and_photographer_sessions_are_not_interchangeable(
    client, owner, make_client, process
):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    g = _guest(make_client, create_grant(client, ev["id"]))

    # the guest cookie opens nothing on the photographer API ...
    for url in ("/api/auth/me", "/api/events", f"/api/events/{ev['id']}", f"/api/assets/{a}"):
        assert g.get(url).status_code == 401, url
    assert g.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite"}).status_code == 401
    assert g.patch(f"/api/assets/{a}", json={"hidden": True}).status_code == 401
    # ... and a photographer's session is not a guest session
    for url in ("/api/guest/session", "/api/guest/assets", f"/api/guest/assets/{a}/thumb"):
        assert client.get(url).status_code == 401, url


def test_grant_management_is_tenant_scoped(client, owner, make_client, process):
    ev = new_event(client)
    grant = create_grant(client, ev["id"])
    a = add_photo(client, ev["id"], [0])

    other = make_client()
    register(other)  # a different organization
    assert other.get(f"/api/events/{ev['id']}/grants").status_code == 404
    assert other.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite"}).status_code == 404
    assert other.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 404
    assert other.get(f"/api/events/{ev['id']}/guest-activity").status_code == 404
    assert other.patch(f"/api/assets/{a}", json={"hidden": True}).status_code == 404
    assert make_client().get(f"/api/events/{ev['id']}/grants").status_code == 401  # no login
    # and none of that touched the grant
    g = make_client()
    assert enter(g, grant).status_code == 200


def test_album_scope_must_belong_to_the_event(client, owner):
    ev_a, ev_b = new_event(client, "A"), new_event(client, "B")
    foreign_album = _album(client, ev_b["id"])
    r = client.post(
        f"/api/events/{ev_a['id']}/grants", json={"kind": "invite", "album_id": foreign_album}
    )
    assert r.status_code == 404


def test_grant_input_validation(client, owner):
    ev = new_event(client)
    url = f"/api/events/{ev['id']}/grants"
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    cases = [
        {"kind": "password"},  # needs a password
        {"kind": "password", "password": "short"},
        {"kind": "invite", "password": "not-allowed-here"},
        {"kind": "invite", "expires_at": past},
        {"kind": "invite", "expires_at": "2099-01-01T00:00:00"},  # no time zone
        {"kind": "nonsense"},
        {"kind": "invite", "label": "   "},
    ]
    for body in cases:
        assert client.post(url, json=body).status_code == 422, body


# ---- downloads, favourites, exit ----------------------------------------------------------
def test_download_is_a_stripped_preview_and_needs_permission(client, owner, make_client, process):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    no = _guest(make_client, create_grant(client, ev["id"]))
    assert no.get(f"/api/guest/assets/{a}/download").status_code == 403
    assert no.get("/api/guest/assets").json()["items"][0]["download_url"] is None

    yes = _guest(make_client, create_grant(client, ev["id"], can_download=True))
    item = yes.get("/api/guest/assets").json()["items"][0]
    r = yes.get(item["download_url"])
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment")
    assert b"Exif" not in r.content[:200]  # derivative: EXIF/GPS were dropped when it was made


def test_favorites_belong_to_one_guest_session(client, owner, make_client, process):
    ev = new_event(client)
    a, b = add_photo(client, ev["id"], [0]), add_photo(client, ev["id"], [1])
    process()
    grant = create_grant(client, ev["id"])
    g1, g2 = _guest(make_client, grant), _guest(make_client, grant)

    assert g1.put(f"/api/guest/favorites/{a}").status_code == 204
    assert g1.put(f"/api/guest/favorites/{a}").status_code == 204  # idempotent
    assert [x["id"] for x in g1.get("/api/guest/favorites").json()["items"]] == [a]
    flags = {x["id"]: x["favorite"] for x in g1.get("/api/guest/assets").json()["items"]}
    assert flags == {a: True, b: False}
    assert g2.get("/api/guest/favorites").json()["total"] == 0  # someone else's list
    assert g1.delete(f"/api/guest/favorites/{a}").status_code == 204
    assert g1.get("/api/guest/favorites").json()["total"] == 0


def test_exit_ends_the_session_and_removes_its_data(client, owner, make_client, process, db):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    g = _guest(make_client, create_grant(client, ev["id"]))
    g.put(f"/api/guest/favorites/{a}")
    assert g.post("/api/guest/exit").status_code == 204
    assert g.get("/api/guest/session").status_code == 401
    assert db.execute(text("SELECT count(*) FROM favorite")).scalar() == 0


def test_entering_another_link_ends_the_previous_session(client, owner, make_client, db):
    ev_a, ev_b = new_event(client, "A"), new_event(client, "B")
    g = make_client()
    assert enter(g, create_grant(client, ev_a["id"])).status_code == 200
    assert enter(g, create_grant(client, ev_b["id"])).status_code == 200
    assert g.get("/api/guest/session").json()["event"]["name"] == "B"
    rows = db.execute(
        text("SELECT revoked_at IS NOT NULL FROM guest_session ORDER BY created_at")
    ).all()
    assert [r[0] for r in rows] == [True, False]


# ---- photographer-side bookkeeping ------------------------------------------------------------
def test_grants_list_shows_state_and_active_sessions(client, owner, make_client):
    ev = new_event(client)
    keep, drop = create_grant(client, ev["id"], label="keep"), create_grant(client, ev["id"])
    _guest(make_client, keep), _guest(make_client, keep)
    client.post(f"/api/grants/{drop['id']}/revoke", json={"confirm_text": "REVOKE"})
    rows = {g["id"]: g for g in client.get(f"/api/events/{ev['id']}/grants").json()}
    assert rows[keep["id"]]["active_sessions"] == 2 and rows[keep["id"]]["revoked_at"] is None
    assert rows[drop["id"]]["revoked_at"] is not None
    assert client.post(f"/api/grants/{drop['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204  # revoking twice is fine


def test_guest_activity_counts_without_identifying_anyone(client, owner, make_client):
    ev = new_event(client)
    grant = create_grant(client, ev["id"])
    _guest(make_client, grant), _guest(make_client, grant)
    assert client.get(f"/api/events/{ev['id']}/guest-activity").json() == {
        "guest_sessions": 2,
        "active_guest_sessions": 2,
        "searches": 0,
        "consents_active": 0,
        "consents_withdrawn": 0,
    }


def test_access_decisions_are_audited_without_secrets(client, owner, make_client, db):
    ev = new_event(client)
    grant = create_grant(client, ev["id"])
    enter(make_client(), "z" * 43)
    revoked = create_grant(client, ev["id"])
    client.post(f"/api/grants/{revoked['id']}/revoke", json={"confirm_text": "REVOKE"})
    enter(make_client(), revoked)
    enter(make_client(), grant)
    rows = db.execute(
        text(
            "SELECT action, decision, meta::text FROM audit_event WHERE action LIKE 'guest.%' OR action LIKE 'grant.%'"
        )
    ).all()
    actions = {(r[0], r[1]) for r in rows}
    assert {
        ("grant.create", "allow"),
        ("grant.revoke", "allow"),
        ("guest.enter", "deny"),
        ("guest.enter", "allow"),
    } <= actions
    assert grant["token"] not in str(rows) and revoked["token"] not in str(rows)


def test_guest_session_hours_setting_is_honoured(client, owner, make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_session_hours", 1)
    ev = new_event(client)
    g = _guest(make_client, create_grant(client, ev["id"]))
    expires = datetime.fromisoformat(g.get("/api/guest/session").json()["expires_at"])
    assert expires - datetime.now(UTC) <= timedelta(hours=1, seconds=5)


def test_grant_patch_toggles_download_and_require_otp(client, owner, make_client, process):
    ev = new_event(client)
    add_photo(client, ev["id"], [0])
    process()
    grant = create_grant(client, ev["id"], label="Family")
    assert grant["can_download"] is False and grant["require_otp"] is False

    r = client.patch(f"/api/grants/{grant['id']}", json={"can_download": True, "require_otp": True})
    assert r.status_code == 200, r.text
    assert r.json()["can_download"] is True and r.json()["require_otp"] is True

    g = make_client()
    assert enter(g, grant).status_code == 401


def test_require_otp_requests_dev_test_otp_and_rejects_wrong_code(client, owner, make_client, db):
    ev = new_event(client)
    grant = create_grant(client, ev["id"], label="OTP link", require_otp=True)
    assert grant["require_otp"] is True

    g = make_client()
    r = enter(g, grant)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "otp_required"

    req = g.post(
        "/api/guest/otp/request",
        json={"token": grant["token"], "contact": " Asha@Example.com "},
    )
    assert req.status_code == 200, req.text
    chal = req.json()
    # no mail server in this test, so the code is shown on screen instead of being sent
    assert (chal["channel"], chal["contact"]) == ("screen", "asha@example.com") and len(chal["test_otp"]) == 6

    bad = g.post(
        "/api/guest/enter",
        json={
            "token": grant["token"],
            "contact": chal["contact"],
            "otp_code": "000000" if chal["test_otp"] != "000000" else "999999",
            "challenge_token": chal["challenge_token"],
        },
    )
    assert bad.status_code == 401 and bad.json()["detail"]["code"] == "wrong_otp"

    ok = g.post(
        "/api/guest/enter",
        json={
            "token": grant["token"],
            "contact": chal["contact"],
            "otp_code": chal["test_otp"],
            "challenge_token": chal["challenge_token"],
        },
    )
    assert ok.status_code == 200, ok.text
    row = db.execute(
        text("SELECT contact_channel, contact_value, otp_verified_at IS NOT NULL FROM guest_session ORDER BY created_at DESC LIMIT 1")
    ).one()
    assert tuple(row) == ("email", None, True)  # the address itself is not kept


def test_reveal_grant_share_reopens_without_revoking_and_rejects_legacy_unrecoverable(
    client, owner, make_client, db
):
    ev = new_event(client)
    grant = create_grant(client, ev["id"], label="Printed standee")
    listed = client.get(f"/api/events/{ev['id']}/grants").json()
    assert listed[0]["can_reopen"] is True
    assert listed[0]["created_by_name"] == owner["display_name"]

    revealed = client.get(f"/api/grants/{grant['id']}/share")
    assert revealed.status_code == 200, revealed.text
    assert revealed.json()["token"] == grant["token"]
    assert revealed.json()["url"] == grant["url"]

    # guest session stays valid after revealing
    g = make_client()
    assert enter(g, grant).status_code == 200

    # reveal was audited without leaking secrets
    row = db.execute(
        text("SELECT action, actor_user_id::text, meta::text FROM audit_event WHERE action = 'grant.reveal'")
    ).one()
    assert row[0] == "grant.reveal" and row[1] == owner["id"]
    assert grant["token"] not in row[2]

    # legacy random token hash cannot be reconstructed
    db.execute(
        text("UPDATE access_grant SET token_hash = :h WHERE id = :i"),
        {"h": sha("legacy-random-token"), "i": grant["id"]},
    )
    db.commit()
    assert client.get(f"/api/events/{ev['id']}/grants").json()[0]["can_reopen"] is False
    assert client.get(f"/api/grants/{grant['id']}/share").status_code == 409


def test_verified_revoke_and_replace_require_confirmation_or_otp_and_track_actor(
    client, owner, make_client, db
):
    ev = new_event(client)
    g1 = create_grant(client, ev["id"], label="Venue QR")
    g2 = create_grant(client, ev["id"], label="VIP QR")

    # missing confirmation is rejected on replace and post-revoke
    assert client.post(f"/api/grants/{g1['id']}/replace", json={}).status_code == 422
    assert (
        client.post(f"/api/grants/{g1['id']}/revoke", json={"confirm_text": "wrong"}).status_code
        == 422
    )

    # typed confirmation revokes with actor + reason tracking
    r_rev = client.post(
        f"/api/grants/{g1['id']}/revoke",
        json={"confirm_text": "REVOKE", "reason": "Printed wrong venue date"},
    )
    assert r_rev.status_code == 204, r_rev.text

    # account OTP verifies replace
    otp_req = client.post(f"/api/grants/{g2['id']}/action-otp", json={"action": "replace"})
    assert otp_req.status_code == 200, otp_req.text
    chal = otp_req.json()
    assert len(chal["test_otp"]) == 6

    bad_rep = client.post(
        f"/api/grants/{g2['id']}/replace",
        json={"otp_code": "000000" if chal["test_otp"] != "000000" else "999999", "challenge_token": chal["challenge_token"]},
    )
    assert bad_rep.status_code == 401

    ok_rep = client.post(
        f"/api/grants/{g2['id']}/replace",
        json={
            "otp_code": chal["test_otp"],
            "challenge_token": chal["challenge_token"],
            "reason": "Rotating VIP QR",
        },
    )
    assert ok_rep.status_code == 201, ok_rep.text
    fresh = ok_rep.json()

    rows = {g["id"]: g for g in client.get(f"/api/events/{ev['id']}/grants").json()}
    assert rows[g1["id"]]["revoked_by_name"] == owner["display_name"]
    assert rows[g1["id"]]["revoke_reason"] == "Printed wrong venue date"
    assert rows[g2["id"]]["revoked_by_name"] == owner["display_name"]
    assert rows[g2["id"]]["revoke_reason"] == "Rotating VIP QR"
    assert rows[g2["id"]]["replaced_by_id"] == fresh["id"]


