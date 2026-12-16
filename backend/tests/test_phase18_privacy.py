"""Phase 18: analytics must never identify, track or profile a person. These tests look at what is
stored (audit rows, the lead table), at everything the analytics, report and CSV endpoints return, and
at the analytics code itself. Every photo is synthetic and every address is @example.com."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.guest_support import selfie
from tests.test_phase18_analytics import build, guest_in, numbers, run_visits

APP = Path(__file__).resolve().parents[1] / "app"

# the only things a guest audit row may carry: counts, ids of the event's own things, and yes/no flags
ALLOWED_META = {
    "guest.enter": {"grant", "returning", "src", "via"},
    "guest.preview": {"grant"},
    "guest.search": {"grant", "preview", "result_count", "count", "matched"},
    "guest.download": {"grant", "preview", "kind", "quality", "count"},
    "guest.share": {"grant", "preview"},
    "guest.consent_granted": {"grant", "preview", "notice_version"},
    "guest.export.request": {"grant", "preview", "session", "scope", "count", "photos", "quality"},
    "guest.lead": set(),
}
FORBIDDEN_KEYS = {"ip", "ip_address", "email", "user_agent", "agent", "cookie", "token", "fingerprint", "embedding", "session", "session_id", "guest_id", "visitor_id", "device"}


@pytest.fixture
def world(client, owner, make_client, process):
    return build(client, make_client, process)


def _walk(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _walk(k, f"{path}/{k}")
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, value


def test_the_stored_guest_audit_rows_carry_only_counts_and_flags(world, build_exports, db):
    run_visits(world, build_exports)
    rows = db.execute(text("SELECT action, meta FROM audit_event WHERE action LIKE 'guest.%'")).all()
    assert rows
    for action, meta in rows:
        allowed = ALLOWED_META.get(action)
        if allowed is None:  # older guest actions: the analytics code does not read them; still no identifiers
            allowed = set(meta or {}) - FORBIDDEN_KEYS
        extra = set(meta or {}) - allowed
        assert not extra, f"{action} keeps {extra}"
    # the visit row names the link and says whether the browser came back - nothing else about the person
    enters = [m for a, m in rows if a == "guest.enter"]
    assert all(set(m) <= {"grant", "returning", "src", "via"} for m in enters)
    assert {m.get("returning") for m in enters} == {True, False}


def test_no_stored_guest_row_names_a_session_an_address_or_a_network_address(world, build_exports, db):
    run_visits(world, build_exports)
    sessions = [str(s) for s in db.execute(text("SELECT id FROM guest_session")).scalars()]
    assert sessions
    dump = json.dumps(
        [
            [str(c) for c in r]
            for r in db.execute(
                text("SELECT action, object_type, object_id, meta::text FROM audit_event WHERE action LIKE 'guest.%'")
            )
        ]
    )
    # the ZIP request keeps its session id (it is how the funnel is counted inside the database) - and
    # that id is never shown anywhere; every other guest row has none
    for s in sessions:
        for action, meta in db.execute(
            text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'guest.%' AND meta::text LIKE :s"),
            {"s": f"%{s}%"},
        ):
            assert action == "guest.export.request", f"{action} keeps a session id"
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", dump)  # no IPv4 address
    assert "@" not in dump and "Mozilla" not in dump


def test_nothing_returned_by_analytics_the_csv_or_the_report_can_be_traced_to_a_person(
    world, build_exports, db
):
    c = world.client
    run_visits(world, build_exports)
    token = c.post(f"/api/events/{world.eid}/report-link").json()["path"].rsplit("/", 1)[-1]
    sessions = [str(s) for s in db.execute(text("SELECT id FROM guest_session")).scalars()]
    raw = [
        c.get(f"/api/events/{world.eid}/analytics").text,
        c.get(f"/api/events/{world.eid}/analytics", params={"grain": "hour", "from": "2026-12-15", "to": "2026-12-16"}).text,
        c.get(f"/api/events/{world.eid}/analytics/export.csv").content.decode("utf-8-sig"),
        c.get(f"/api/events/{world.eid}/operations").text,
        make_public(world).get(f"/api/report/{token}").text,
    ]
    org = c.get("/api/auth/me").json()["memberships"][0]["org_id"]
    raw.append(c.get(f"/api/workspaces/{org}/analytics").text)
    for body in raw:
        assert body
        for s in sessions:
            assert s not in body
        assert world.link["token"] not in body  # a guest link's secret never appears in a number
        assert "@" not in body.replace("@example.com", "")
        assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", body)
    # no key anywhere is about a person
    for body in raw:
        if body.lstrip().startswith("{"):
            keys = {p.rsplit("/", 1)[-1].lower() for p, _ in _walk(json.loads(body))}
            assert not keys & FORBIDDEN_KEYS, keys & FORBIDDEN_KEYS


def make_public(world):
    return world.make_client()  # no sign-in, no guest cookie


def test_the_public_report_holds_only_aggregates(world, build_exports):
    run_visits(world, build_exports)
    c = world.client
    token = c.post(f"/api/events/{world.eid}/report-link").json()["path"].rsplit("/", 1)[-1]
    r = make_public(world).get(f"/api/report/{token}")
    assert r.status_code == 200
    rep = r.json()
    assert r.headers["cache-control"] == "no-store" and "noindex" in r.headers["x-robots-tag"]
    # everything in it is a number, a name of the event, a date or a label the host chose
    assert not {"links", "photographers", "leads", "replies", "operations"} & set(rep)
    uuid_like = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
    for path, v in _walk(rep):
        if isinstance(v, str):
            assert not any(x in v for x in ("@", "<", "http")) and not uuid_like.search(v), (path, v)


def test_the_src_field_takes_one_value_and_nothing_else(world, db):
    for bad in ("link", "alert_email", "QR", "qr ", "x" * 500, "<script>", ""):
        r = world.make_client().post("/api/guest/enter", json={"token": world.link["token"], "src": bad})
        assert r.status_code == 422, bad
    guest_in(world, src="qr")
    assert db.execute(text("SELECT meta->>'src' FROM audit_event WHERE action = 'guest.enter'")).scalar() == "qr"
    # a browser with no value is a plain link visit - the answer is never guessed from headers
    guest_in(world)
    srcs = db.execute(text("SELECT meta->>'src' FROM audit_event WHERE action = 'guest.enter' ORDER BY created_at")).scalars().all()
    assert srcs == ["qr", "link"]


def test_the_unique_visitor_number_never_needs_an_identifier(world, db):
    guest_in(world)
    g = guest_in(world)
    guest_in(world, cookie_from=g)
    a = numbers(world.client, world.eid)
    assert (a["visits"], a["unique_visitors"]) == (3, 2)
    cols = {r[0] for r in db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'guest_session'"))}
    assert not {c for c in cols if re.search(r"ip|agent|fingerprint|device|email", c)}


def test_analytics_never_reads_face_data():
    for name in ("analytics.py", "metrics.py", "leads.py", "overlay.py"):
        src = (APP / name).read_text(encoding="utf-8").lower()
        for banned in ("face_embedding", "guest_match", "embedding", "selfie", "matcher", "sface", "yunet"):
            assert banned not in src, f"{name} mentions {banned}"
    for name in ("analytics.py", "leads.py"):
        src = (APP / "api" / name).read_text(encoding="utf-8").lower()
        for banned in ("face_embedding", "guest_match", "embedding", "selfie"):
            assert banned not in src, f"api/{name} mentions {banned}"


def test_a_search_is_counted_but_what_was_found_is_not_linked_to_anyone(world, db):
    g = guest_in(world)
    assert selfie(g, [0]).json()["count"] == 1
    a = numbers(world.client, world.eid)
    assert a["discovery"]["found"] == 1
    row = db.execute(text("SELECT meta FROM audit_event WHERE action = 'guest.search'")).scalar()
    assert set(row) <= ALLOWED_META["guest.search"]
    # the search row has no photo id: how many were found is all that is kept
    assert not any(str(i) in json.dumps(row) for i in world.ids)


def test_no_endpoint_lists_individual_visits(world):
    guest_in(world)
    c = world.client
    for path in ("visits", "visitors", "sessions", "guests"):
        assert c.get(f"/api/events/{world.eid}/analytics/{path}").status_code in (404, 405)
        assert c.get(f"/api/events/{world.eid}/{path}").status_code in (404, 405)


def test_the_export_audit_keeps_a_row_count_and_no_content(world, db):
    guest_in(world)
    world.client.get(f"/api/events/{world.eid}/analytics/export.csv")
    meta = db.execute(text("SELECT meta FROM audit_event WHERE action = 'analytics.export'")).scalar()
    assert set(meta) == {"rows"} and isinstance(meta["rows"], int)
