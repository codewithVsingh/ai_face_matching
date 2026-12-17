"""Phase 13: replacing a link (new secret, same settings, old one ended) and per-link usage counts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import team_of


def _replace(client, grant, **body):
    return client.post(
        f"/api/grants/{grant['id']}/replace", json={"confirm_text": "REPLACE", **body}
    )


def _listed(client, event_id):
    return {g["id"]: g for g in client.get(f"/api/events/{event_id}/grants").json()}


def test_replacing_a_link_gives_a_new_secret_with_the_same_settings(client, owner):
    ev = new_event(client)
    album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Haldi"}).json()["id"]
    old = create_grant(
        client,
        ev["id"],
        label="Haldi only",
        album_id=album,
        can_download=True,
        download_quality="original",
    )
    r = _replace(client, old)
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["token"] != old["token"] and new["id"] != old["id"]
    assert new["path"] == f"/g/{new['token']}" and new["url"].endswith(new["path"])
    assert (new["label"], new["album_id"], new["can_download"], new["download_quality"]) == (
        "Haldi only",
        album,
        True,
        "original",
    )
    listed = _listed(client, ev["id"])
    assert listed[old["id"]]["revoked_at"] is not None and listed[new["id"]]["revoked_at"] is None
    assert "token" not in str(listed[new["id"]])  # the secret is still shown once only


def test_the_old_link_stops_working_and_its_guests_are_signed_out(
    client, owner, make_client, process, db
):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    old = create_grant(client, ev["id"])
    g = make_client()
    assert enter(g, old).status_code == 200
    assert g.put(f"/api/guest/favorites/{a}").status_code == 204
    new = _replace(client, old).json()
    assert g.get("/api/guest/session").status_code == 401
    assert enter(make_client(), old).status_code == 404
    fresh = make_client()
    assert (
        enter(fresh, new).status_code == 200 and fresh.get("/api/guest/assets").status_code == 200
    )
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar() == 0


def test_a_password_link_keeps_its_password(client, owner, make_client):
    ev = new_event(client)
    old = create_grant(client, ev["id"], kind="password", password="velvet rope 42")
    new = _replace(client, old).json()
    assert new["kind"] == "password"
    assert enter(make_client(), new).status_code in (401, 403, 422)  # needs the password
    assert enter(make_client(), new, "wrong password!").status_code in (401, 403, 404)
    assert enter(make_client(), new, "velvet rope 42").status_code == 200


def test_an_expired_link_needs_a_new_expiry_so_it_never_lives_longer_silently(
    client, owner, make_client, db
):
    ev = new_event(client)
    old = create_grant(
        client, ev["id"], expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat()
    )
    db.execute(
        text("UPDATE access_grant SET expires_at = now() - interval '1 minute' WHERE id = :i"),
        {"i": old["id"]},
    )
    db.commit()
    assert _replace(client, old).status_code == 422
    later = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    r = _replace(client, old, expires_at=later)
    assert r.status_code == 201 and r.json()["expires_at"] is not None
    assert enter(make_client(), r.json()).status_code == 200
    assert _replace(client, r.json(), expires_at="2020-01-01T00:00:00Z").status_code == 422


def test_only_people_who_manage_sharing_can_replace_and_others_cannot_see_it(
    client, owner, make_client
):
    ev = new_event(client)
    old = create_grant(client, ev["id"])
    outsider = make_client()
    register(outsider)
    assert _replace(outsider, old).status_code == 404  # another workspace learns nothing
    team_owner, _org, members = team_of(make_client, roles=("collaborator",))
    collab = members["collaborator"][0]
    ev2 = team_owner.post("/api/events", json={"name": "Reception"}).json()
    g2 = create_grant(team_owner, ev2["id"])
    assert _replace(collab, g2).status_code in (403, 404)  # not assigned, no sharing rights
    assert _listed(team_owner, ev2["id"])[g2["id"]]["revoked_at"] is None  # untouched


def test_an_archived_event_and_a_preview_cannot_be_replaced(client, owner, db):
    ev = new_event(client)
    pv = client.post(f"/api/events/{ev['id']}/guest-preview", json={})
    assert pv.status_code == 201
    old = create_grant(client, ev["id"])
    pid = db.execute(text("SELECT id FROM access_grant WHERE preview")).scalar()
    assert client.post(f"/api/grants/{pid}/replace", json={"confirm_text": "REPLACE"}).status_code == 404  # not a shareable link
    assert client.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    assert _replace(client, old).status_code == 409


def test_replacing_is_audited_without_any_secret(client, owner, db):
    ev = new_event(client)
    old = create_grant(client, ev["id"])
    new = _replace(client, old).json()
    rows = db.execute(
        text("SELECT action, object_id, meta::text FROM audit_event WHERE action = 'grant.replace'")
    ).all()
    assert len(rows) == 1 and str(rows[0][1]) == old["id"]
    assert new["id"] in rows[0][2]
    assert old["token"] not in rows[0][2] and new["token"] not in rows[0][2]


def test_links_report_visits_and_searches_without_identifying_anyone(
    client, owner, make_client, db
):
    ev = new_event(client)
    link = create_grant(client, ev["id"], label="Family")
    quiet = create_grant(client, ev["id"], label="Unused")
    for _ in range(3):
        assert enter(make_client(), link).status_code == 200
    db.execute(text("UPDATE guest_session SET search_count = 2"))
    db.commit()
    client.post(
        f"/api/events/{ev['id']}/guest-preview", json={"grant_id": link["id"]}
    )  # not a visit
    listed = _listed(client, ev["id"])
    assert (listed[link["id"]]["visits"], listed[link["id"]]["searches"]) == (3, 6)
    assert listed[link["id"]]["last_visit_at"] is not None
    assert (listed[quiet["id"]]["visits"], listed[quiet["id"]]["last_visit_at"]) == (0, None)
    assert set(listed[link["id"]]) >= {"visits", "searches", "last_visit_at", "active_sessions"}
    assert "email" not in str(listed) and "session" not in set(listed[link["id"]]) - {
        "active_sessions"
    }
