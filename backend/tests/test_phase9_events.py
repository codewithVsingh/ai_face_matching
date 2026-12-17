"""Phase 9: event details, dashboard, per-event team assignment (P8-3) and the optional AI helpers.
Server-side rules only; the portal is covered by vitest. The AI provider is always mocked."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import text

from app import ai
from app.config import get_settings
from tests.conftest import jpeg_bytes, new_event, register, upload
from tests.test_phase8_workspace import H, org_of, team_of

FAKE_KEY = "test-key-not-real"


# ---- event creation and details ----------------------------------------------------------------
def test_event_needs_only_a_name_and_existing_style_still_works(client):
    register(client)
    r = client.post("/api/events", json={"name": "Quick"})
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["event_type"] is None and e["location"] is None and e["client_name"] is None
    assert e["published"] is False and e["album_count"] == 0 and e["cover_url"] is None
    assert e["my_role"] == "owner" and "event.edit" in e["access"]


def test_create_with_every_optional_field_and_edit_persists(client):
    register(client)
    r = client.post("/api/events", json={
        "name": "Priya & Arjun", "event_type": "wedding", "event_date": "2027-02-10",
        "end_date": "2027-02-12", "location": "Jaipur", "description": "Three days of joy.",
        "client_name": "Priya", "client_email": "priya@example.com", "client_phone": "+91 98765 43210",
        "internal_notes": "Send the teaser first.",
    })  # fmt: skip
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    p = client.patch(
        f"/api/events/{eid}", json={"location": "Udaipur", "event_type": "Sangeet night"}
    )
    assert p.status_code == 200 and p.json()["location"] == "Udaipur"
    got = client.get(f"/api/events/{eid}").json()
    assert got["event_type"] == "Sangeet night"  # a custom type is kept as typed
    assert got["client_email"] == "priya@example.com" and got["end_date"] == "2027-02-12"
    cleared = client.patch(f"/api/events/{eid}", json={"description": ""}).json()
    assert cleared["description"] in ("", None) and cleared["client_name"] == "Priya"


@pytest.mark.parametrize("body", [
    {"name": "X", "client_email": "nope"},
    {"name": "X", "client_phone": "call me maybe"},
    {"name": "X", "event_date": "2027-03-05", "end_date": "2027-03-01"},
    {"name": "   "},
    {"name": "X", "description": "d" * 1501},
])  # fmt: skip
def test_event_validation_rejects_bad_values(client, body):
    register(client)
    assert client.post("/api/events", json=body).status_code == 422


def test_cover_must_be_a_ready_photo_of_the_same_event(client, process):
    register(client)
    a, b = new_event(client, "A"), new_event(client, "B")
    pa = upload(client, a["id"], jpeg_bytes(1)).json()["id"]
    pb = upload(client, b["id"], jpeg_bytes(2)).json()["id"]
    process()
    assert client.patch(f"/api/events/{a['id']}", json={"cover_asset_id": pb}).status_code in (
        404,
        422,
    )
    ok = client.patch(f"/api/events/{a['id']}", json={"cover_asset_id": pa})
    assert ok.status_code == 200 and ok.json()["cover_url"] == f"/api/assets/{pa}/thumb"
    assert (
        client.patch(f"/api/events/{a['id']}", json={"cover_asset_id": None}).json()["cover_url"]
        is None
    )


def test_archive_restore_and_published_is_derived_from_a_live_link(client):
    register(client)
    e = new_event(client)
    assert client.get(f"/api/events/{e['id']}").json()["published"] is False  # private by default
    g = client.post(f"/api/events/{e['id']}/grants", json={"kind": "invite"})
    assert g.status_code == 201
    assert client.get(f"/api/events/{e['id']}").json()["published"] is True
    assert client.post(f"/api/grants/{g.json()['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    assert client.get(f"/api/events/{e['id']}").json()["published"] is False  # revoked => private
    assert (
        client.patch(f"/api/events/{e['id']}", json={"state": "archived"}).json()["state"]
        == "archived"
    )
    assert client.post(f"/api/events/{e['id']}/grants", json={"kind": "invite"}).status_code == 409
    assert (
        client.patch(f"/api/events/{e['id']}", json={"state": "active"}).json()["state"] == "active"
    )
    assert (
        client.get(f"/api/events/{e['id']}").json()["published"] is False
    )  # restoring never publishes


def test_event_counts_and_activity_are_real(client, process):
    register(client)
    e = new_event(client)
    client.post(f"/api/events/{e['id']}/albums", json={"title": "Ceremony"})
    upload(client, e["id"], jpeg_bytes(3))
    process()
    row = next(x for x in client.get("/api/events").json() if x["id"] == e["id"])
    assert row["asset_count"] == 1 and row["album_count"] == 1 and row["last_activity_at"]


# ---- dashboard ---------------------------------------------------------------------------------
def test_dashboard_numbers_come_from_the_database(client, process):
    register(client)
    empty = client.get("/api/dashboard").json()
    assert (
        empty["events_total"] == 0 and empty["photos_total"] == 0 and empty["recent_events"] == []
    )
    e1, e2 = new_event(client, "One"), new_event(client, "Two")
    client.patch(f"/api/events/{e2['id']}", json={"state": "archived"})
    client.post(f"/api/events/{e1['id']}/grants", json={"kind": "invite"})
    upload(client, e1["id"], jpeg_bytes(4))
    upload(client, e1["id"], jpeg_bytes(5))
    process()
    d = client.get("/api/dashboard").json()
    assert (d["events_total"], d["events_active"], d["events_archived"]) == (2, 1, 1)
    assert d["events_published"] == 1 and d["events_unpublished"] == 0
    assert d["photos_total"] == 2 and d["photos_ready"] == 2 and d["photos_failed"] == 0
    assert next(x["name"] for x in d["recent_events"]) == "One"


def test_dashboard_is_scoped_to_the_workspace_and_assignments(make_client):
    owner, org, m = team_of(make_client, ("collaborator",))
    collab, info = m["collaborator"]
    e1, e2 = new_event(owner, "Mine"), new_event(owner, "Other")
    assert collab.get("/api/dashboard", headers={H: org}).json()["events_total"] == 0
    uid = _uid(owner, org, info["email"])
    assert owner.post(f"/api/events/{e1['id']}/team", json={"user_id": uid}).status_code == 201
    d = collab.get("/api/dashboard", headers={H: org}).json()
    assert d["events_total"] == 1 and d["recent_events"][0]["id"] == e1["id"]
    other = make_client()
    register(other)
    assert other.get("/api/dashboard").json()["events_total"] == 0  # another workspace sees nothing
    assert e2["id"] not in [x["id"] for x in collab.get("/api/events", headers={H: org}).json()]


# ---- event team assignment (P8-3) --------------------------------------------------------------
def _uid(owner, org, email):
    members = owner.get(f"/api/workspaces/{org}/members").json()
    return next(m["user_id"] if "user_id" in m else m["id"] for m in members if m["email"] == email)


def test_collaborator_reaches_only_assigned_events_and_removal_revokes_at_once(
    make_client, process
):
    owner, org, m = team_of(make_client, ("collaborator",))
    collab, info = m["collaborator"]
    e = new_event(owner, "Assigned")
    other = new_event(owner, "Not assigned")
    pid = upload(owner, e["id"], jpeg_bytes(6)).json()["id"]
    process()
    h = {H: org}
    assert collab.get(f"/api/events/{e['id']}", headers=h).status_code == 404  # not assigned yet
    assert collab.get(f"/api/events/{e['id']}/assets", headers=h).status_code == 404
    uid = _uid(owner, org, info["email"])
    assert owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid}).status_code == 201
    assert (
        owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid}).json()["created"] is False
    )
    got = collab.get(f"/api/events/{e['id']}", headers=h)
    assert got.status_code == 200 and got.json()["my_role"] == "collaborator"
    assert collab.get(f"/api/events/{e['id']}/assets", headers=h).status_code == 200
    assert collab.get(f"/api/assets/{pid}/thumb", headers=h).status_code == 200
    assert (
        collab.get(f"/api/events/{other['id']}", headers=h).status_code == 404
    )  # others stay closed
    assert owner.delete(f"/api/events/{e['id']}/team/{uid}").status_code == 204
    assert collab.get(f"/api/events/{e['id']}", headers=h).status_code == 404  # revoked immediately
    assert collab.get(f"/api/assets/{pid}/thumb", headers=h).status_code == 404
    assert owner.delete(f"/api/events/{e['id']}/team/{uid}").status_code == 404


def test_collaborator_can_work_with_photos_but_not_with_the_sensitive_parts(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("collaborator",),
        permissions_by_role={"collaborator": ["assets.upload", "assets.write", "albums.write"]},
    )
    collab, info = m["collaborator"]
    e = new_event(owner)
    owner.patch(
        f"/api/events/{e['id']}", json={"client_name": "Priya", "internal_notes": "secret note"}
    )
    pid = upload(owner, e["id"], jpeg_bytes(7)).json()["id"]
    process()
    uid = _uid(owner, org, info["email"])
    owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid})
    h = {H: org}
    seen = collab.get(f"/api/events/{e['id']}", headers=h).json()
    assert seen["client_name"] is None and seen["internal_notes"] is None  # client details hidden
    assert upload_as(collab, e["id"], org, 8).status_code in (200, 201, 202)
    assert collab.post(f"/api/events/{e['id']}/albums", json={"title": "Reception"}, headers=h).status_code == 201  # fmt: skip
    for status_code, resp in [
        (None, collab.get(f"/api/assets/{pid}/original", headers=h)),
        (None, collab.post(f"/api/assets/{pid}/trash", headers=h)),
        (None, collab.delete(f"/api/assets/{pid}", headers=h)),
        (None, collab.get(f"/api/events/{e['id']}/people", headers=h)),
        (None, collab.post(f"/api/events/{e['id']}/exports", json={}, headers=h)),
        (None, collab.post(f"/api/events/{e['id']}/grants", json={"kind": "invite"}, headers=h)),
        (None, collab.patch(f"/api/events/{e['id']}", json={"state": "archived"}, headers=h)),
        (None, collab.patch(f"/api/events/{e['id']}", json={"face_search_enabled": True}, headers=h)),
        (None, collab.patch(f"/api/events/{e['id']}", json={"description": "hi"}, headers=h)),
        (None, collab.post(f"/api/events/{e['id']}/delete", json={"confirm_name": e["name"]}, headers=h)),
        (None, collab.patch(f"/api/assets/{pid}", json={"faces_excluded": True}, headers=h)),
        (None, collab.post(f"/api/events/{e['id']}/team", json={"user_id": uid}, headers=h)),
    ]:  # fmt: skip
        assert resp.status_code in (403, 404), (resp.request.method, resp.url, resp.status_code)


def upload_as(c, event_id, org, seed):
    return c.post(
        f"/api/events/{event_id}/assets",
        files={"file": ("p.jpg", jpeg_bytes(seed), "image/jpeg")},
        headers={H: org},
    )


def test_organizer_edits_details_and_manages_links_but_not_photos(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("organizer",),
        permissions_by_role={"organizer": ["event.edit", "links.create"]},
    )
    org_c, info = m["organizer"]
    e = new_event(owner)
    pid = upload(owner, e["id"], jpeg_bytes(9)).json()["id"]
    process()
    h = {H: org}
    owner.post(f"/api/events/{e['id']}/team", json={"user_id": _uid(owner, org, info["email"])})
    assert org_c.patch(f"/api/events/{e['id']}", json={"location": "Goa"}, headers=h).json()["location"] == "Goa"  # fmt: skip
    assert org_c.post(f"/api/events/{e['id']}/grants", json={"kind": "invite"}, headers=h).status_code == 201  # fmt: skip
    assert org_c.get(f"/api/events/{e['id']}", headers=h).json()["published"] is True
    assert org_c.patch(f"/api/events/{e['id']}", json={"state": "archived"}, headers=h).status_code in (403, 404)  # fmt: skip
    assert upload_as(org_c, e["id"], org, 10).status_code in (403, 404)
    assert org_c.get(f"/api/assets/{pid}/original", headers=h).status_code in (403, 404)
    assert org_c.post(f"/api/assets/{pid}/trash", headers=h).status_code in (403, 404)


def test_photographer_keeps_workspace_wide_access_and_only_managers_assign(make_client):
    owner, org, m = team_of(make_client, ("photographer", "collaborator"))
    photog, _pinfo = m["photographer"]
    collab, cinfo = m["collaborator"]
    e = new_event(owner)
    h = {H: org}
    assert (
        photog.get(f"/api/events/{e['id']}", headers=h).status_code == 200
    )  # no assignment needed
    cuid = _uid(owner, org, cinfo["email"])
    assert photog.post(f"/api/events/{e['id']}/team", json={"user_id": cuid}, headers=h).status_code in (403, 404)  # fmt: skip
    assert collab.post(f"/api/events/{e['id']}/team", json={"user_id": cuid}, headers=h).status_code in (403, 404)  # fmt: skip
    t = owner.get(f"/api/events/{e['id']}/team").json()
    assert t["can_manage"] is True and cinfo["email"] in [x["email"] for x in t["candidates"]]
    assert photog.get(f"/api/events/{e['id']}/team", headers=h).json()["can_manage"] is False


def test_assignment_is_isolated_between_workspaces_and_validated(make_client):
    owner, _org, _m = team_of(make_client, ("collaborator",))
    e = new_event(owner)
    stranger = make_client()
    sinfo = register(stranger)
    # a user outside the workspace cannot be assigned, and cannot read or change the team
    out = owner.get("/api/auth/me")
    assert out.status_code == 200
    sid = stranger.get("/api/auth/me").json()["id"]
    assert owner.post(f"/api/events/{e['id']}/team", json={"user_id": sid}).status_code in (
        404,
        422,
    )
    assert stranger.get(f"/api/events/{e['id']}/team").status_code == 404
    assert stranger.get(f"/api/events/{e['id']}").status_code == 404
    assert sinfo["email"].endswith("@example.com")


def test_create_with_assignees_and_removing_a_member_drops_their_assignments(make_client, db):
    owner, org, m = team_of(make_client, ("collaborator",))
    collab, info = m["collaborator"]
    uid = _uid(owner, org, info["email"])
    r = owner.post("/api/events", json={"name": "Team event", "assign_user_ids": [uid]})
    assert r.status_code == 201
    eid = r.json()["id"]
    assert collab.get(f"/api/events/{eid}", headers={H: org}).status_code == 200
    bad = owner.post("/api/events", json={"name": "Bad", "assign_user_ids": ["00000000-0000-0000-0000-000000000001"]})  # fmt: skip
    assert bad.status_code in (404, 422)
    assert owner.get("/api/events").json().count(None) == 0
    assert all(x["name"] != "Bad" for x in owner.get("/api/events").json())  # nothing half-created
    assert owner.delete(f"/api/workspaces/{org}/members/{uid}").status_code in (200, 204)
    left = db.execute(text("SELECT count(*) FROM event_assignment WHERE event_id=:e"), {"e": eid}).scalar_one()  # fmt: skip
    assert left == 0


# ---- the AI helpers (provider always mocked) ---------------------------------------------------
@pytest.fixture
def groq(monkeypatch):
    """A configured key and a scripted provider; the script records what would have been sent."""
    monkeypatch.setattr(get_settings(), "groq_api_key", FAKE_KEY)
    sent: list[list[dict]] = []
    script = {
        "reply": '{"description": "A joyful three-day wedding celebrated with family and friends."}'
    }

    def fake_post(messages, max_tokens):
        sent.append(messages)
        r = script["reply"]
        if isinstance(r, Exception):
            raise r
        return r, 40, 20

    monkeypatch.setattr(ai, "_post", fake_post)
    return sent, script


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "groq_api_key", "")


def test_ai_status_reports_key_presence_only(client, no_key, monkeypatch):
    register(client)
    s = client.get("/api/ai/status").json()
    assert s["configured"] is False and s["model"] is None
    monkeypatch.setattr(get_settings(), "groq_api_key", FAKE_KEY)
    s = client.get("/api/ai/status").json()
    assert s["configured"] is True and FAKE_KEY not in str(s)


def test_missing_key_gives_editable_templates_and_never_calls_the_provider(client, no_key):
    register(client)
    d = client.post(
        "/api/ai/event-description", json={"event_type": "wedding", "place": "Jaipur"}
    ).json()
    assert d["source"] == "template" and "Jaipur" in d["description"] and d["notice"]
    a = client.post(
        "/api/ai/album-suggestions", json={"event_type": "wedding", "style": "Indian"}
    ).json()
    assert a["source"] == "template"
    assert a["albums"] == [
        "Haldi",
        "Mehendi",
        "Sangeet",
        "Wedding Ceremony",
        "Reception",
        "Highlights",
    ]
    other = client.post("/api/ai/album-suggestions", json={"event_type": "corporate"}).json()
    assert "Keynotes" in other["albums"]


def test_ai_output_is_validated_structured_text_and_nothing_private_is_sent(client, groq):
    sent, script = groq
    register(client)
    e = client.post("/api/events", json={"name": "Priya Sharma wedding", "client_name": "Priya Sharma", "internal_notes": "VIP"}).json()  # fmt: skip
    d = client.post("/api/ai/event-description", json={"event_type": "wedding", "place": "Jaipur", "keywords": "mehendi, music"}).json()  # fmt: skip
    assert d["source"] == "ai" and d["notice"] is None and "joyful" in d["description"]
    flat = str(sent)
    for private in ("Priya", "Sharma", "VIP", e["id"], FAKE_KEY):
        assert private not in flat
    script["reply"] = (
        '{"albums": ["Haldi", "Mehendi", "Sangeet", "haldi", "Reception", "x@y.com", 7]}'
    )
    a = client.post("/api/ai/album-suggestions", json={"event_type": "wedding"}).json()
    assert a["source"] == "ai" and a["albums"] == ["Haldi", "Mehendi", "Sangeet", "Reception"]
    assert (
        client.get("/api/events").json()[0]["album_count"] == 0
    )  # suggestions never create albums


@pytest.mark.parametrize("reply,reason", [
    ("not json at all", "invalid"),
    ('{"description": "short"}', "invalid"),
    ('{"unexpected": 1}', "invalid"),
    (ai.AiUnavailable("timeout"), "timeout"),
    (ai.AiUnavailable("rate_limited"), "rate_limited"),
    (ai.AiUnavailable("error"), "error"),
])  # fmt: skip
def test_provider_failures_fall_back_to_the_template_without_retrying(
    client, groq, db, reply, reason
):
    sent, script = groq
    script["reply"] = reply
    register(client)
    r = client.post("/api/ai/event-description", json={"event_type": "birthday"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "template" and body["notice"] and body["description"]
    assert len(sent) == 1  # one attempt, no retry loop
    status = db.execute(text("SELECT status FROM ai_usage")).scalar_one()
    assert status in (reason, "error", "invalid", "rate_limited", "timeout")


def test_after_a_429_the_service_cools_down_instead_of_asking_again(client, groq):
    sent, script = groq
    script["reply"] = ai.AiUnavailable("rate_limited")
    register(client)
    client.post("/api/ai/event-description", json={"event_type": "wedding"})
    script["reply"] = (
        '{"description": "A joyful three-day wedding celebrated with family and friends."}'
    )
    again = client.post("/api/ai/event-description", json={"event_type": "wedding"}).json()
    assert again["source"] == "template" and len(sent) == 1


def test_workspace_budget_is_enforced_and_the_ledger_holds_no_text(client, groq, db, monkeypatch):
    sent, _ = groq
    monkeypatch.setattr(get_settings(), "ai_org_per_day", 2)
    monkeypatch.setattr(get_settings(), "ai_user_per_minute", 50)
    monkeypatch.setattr(get_settings(), "ai_app_per_minute", 50)
    register(client)
    for _ in range(2):
        assert client.post("/api/ai/event-description", json={"event_type": "wedding"}).json()["source"] == "ai"  # fmt: skip
    third = client.post("/api/ai/event-description", json={"event_type": "wedding"}).json()
    assert third["source"] == "template" and len(sent) == 2 and third["notice"]
    cols = {r[0] for r in db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='ai_usage'"))}  # fmt: skip
    assert not cols & {"prompt", "response", "text", "content", "input", "output"}
    assert db.execute(text("SELECT sum(prompt_tokens) FROM ai_usage")).scalar_one() == 80


def test_contact_details_are_refused_before_anything_is_sent(client, groq):
    sent, _ = groq
    register(client)
    for field, value in [("keywords", "call 98765 43210"), ("place", "me@example.com"), ("style", "https://x.example")]:  # fmt: skip
        r = client.post("/api/ai/event-description", json={"event_type": "wedding", field: value})
        assert r.status_code == 422, field
    assert sent == []


def test_real_http_errors_become_safe_reasons(monkeypatch):
    """The adapter itself (not the mock): 429, 500, timeout and broken JSON never leak or raise."""
    monkeypatch.setattr(get_settings(), "groq_api_key", FAKE_KEY)
    monkeypatch.setattr(get_settings(), "ai_base_url", "http://ai.test/v1")  # never the real host
    original = httpx.Client

    def run(handler):
        transport = httpx.MockTransport(handler)

        class Patched(original):
            def __init__(self, *a, **k):
                k["transport"] = transport
                super().__init__(*a, **k)

        monkeypatch.setattr(httpx, "Client", Patched)
        return ai.post_chat

    seen = {}

    def ok(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}})  # fmt: skip

    assert run(ok)([{"role": "user", "content": "hi"}], 50) == ("{}", 3, 2)
    assert "gpt-oss-20b" in seen["body"] and seen["auth"] == f"Bearer {FAKE_KEY}"
    for status, reason in [(429, "rate_limited"), (500, "error"), (401, "error")]:
        post = run(lambda r, s=status: httpx.Response(s, text="secret body"))
        with pytest.raises(ai.AiUnavailable) as exc:
            post([], 10)
        assert exc.value.reason == reason and "secret" not in str(exc.value)
    with pytest.raises(ai.AiUnavailable) as exc:
        run(lambda r: httpx.Response(200, json={"nope": 1}))([], 10)
    assert exc.value.reason == "invalid"

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ai.AiUnavailable) as exc:
        run(slow)([], 10)
    assert exc.value.reason == "timeout"


def test_ai_tools_need_a_writing_role(make_client, groq):
    owner, org, m = team_of(make_client, ("collaborator", "organizer"))
    for role in ("collaborator", "organizer"):
        c, _ = m[role]
        assert c.post("/api/ai/event-description", json={"event_type": "wedding"}, headers={H: org}).status_code == 403  # fmt: skip
        assert c.post("/api/ai/album-suggestions", json={"event_type": "wedding"}, headers={H: org}).status_code == 403  # fmt: skip
    assert make_client().post("/api/ai/event-description", json={"event_type": "wedding"}).status_code == 401  # fmt: skip
    assert org_of(owner) == org


def test_token_budget_is_checked_before_a_request_and_actual_usage_replaces_the_estimate(
    client, groq, db, monkeypatch
):
    sent, _ = groq
    register(client)
    monkeypatch.setattr(
        get_settings(), "ai_app_tokens_per_minute", 800
    )  # below one worst-case request
    r = client.post("/api/ai/event-description", json={"event_type": "wedding"}).json()
    assert r["source"] == "template" and "allowance" in r["notice"] and sent == []
    monkeypatch.setattr(get_settings(), "ai_app_tokens_per_minute", 6000)
    assert client.post("/api/ai/event-description", json={"event_type": "wedding"}).json()["source"] == "ai"  # fmt: skip
    # the reservation (estimate + max output) was replaced by the provider's real 40 + 20
    assert db.execute(text("SELECT prompt_tokens + completion_tokens FROM ai_usage")).scalar_one() == 60  # fmt: skip


def test_defaults_stay_below_the_free_plan_allowance_and_tests_cannot_reach_the_real_provider():
    s = get_settings()
    assert (s.ai_app_per_minute, s.ai_app_per_day) == (8, 80)
    assert (s.ai_app_tokens_per_minute, s.ai_app_tokens_per_day) == (6000, 150_000)
    assert (s.ai_org_per_day, s.ai_user_per_minute) == (10, 2)
    with pytest.raises(AssertionError):
        ai._post([], 10)  # the autouse guard
    assert "groq.com" in s.ai_base_url
    with pytest.raises(ai.AiUnavailable):
        ai.post_chat([], 10)  # the second lock inside the adapter


def test_description_refine_and_three_per_day_event_limit(client, owner):
    register(client)
    ev1 = new_event(client, "Anchetty BRM")
    ev2 = new_event(client, "Second Event")

    st0 = client.get(f"/api/ai/status?event_id={ev1['id']}").json()
    assert st0["event_desc_used_today"] == 0
    assert st0["event_desc_limit_today"] == 3
    assert st0["event_desc_remaining_today"] == 3

    for i in range(1, 4):
        r = client.post(
            "/api/ai/event-description",
            json={
                "event_id": ev1["id"],
                "event_type": "sports",
                "place": "Anchetty",
                "draft_text": "morning 10k race, 400 runners, medal ceremony",
                "mode": "refine",
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert "morning 10k race" in body["description"].lower()
        assert body["used_today"] == i
        assert body["limit_today"] == 3
        assert body["remaining_today"] == 3 - i

    # 4th call on the same event today is rejected with 429
    over = client.post(
        "/api/ai/event-description",
        json={
            "event_id": ev1["id"],
            "event_type": "sports",
            "draft_text": "more notes",
            "mode": "refine",
        },
    )
    assert over.status_code == 429

    # Another event still has all 3 free uses available today
    ev2_status = client.get(f"/api/ai/status?event_id={ev2['id']}").json()
    assert ev2_status["event_desc_remaining_today"] == 3

    # Internal AI usage audits do not clutter the workspace activity feed
    acts = client.get("/api/activity").json()["items"]
    assert all(a["action"] != "ai.event_description" for a in acts)
