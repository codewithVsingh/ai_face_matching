"""Guest data is removed when its reason to exist has ended (worker sweep, research P16)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.retention import purge_guest_data
from tests.conftest import new_event
from tests.guest_support import add_photo, create_grant, enter, selfie


def _count(db, table: str) -> int:
    return db.execute(text(f"SELECT count(*) FROM {table}")).scalar()


def test_expired_sessions_lose_their_matches_favorites_and_consent(
    client, owner, make_client, scripted_engine, process, db
):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    a = add_photo(client, ev["id"], [0])
    process()
    grant = create_grant(client, ev["id"])
    live, dying = make_client(), make_client()
    for g in (live, dying):
        enter(g, grant)
        assert selfie(g, [0]).status_code == 200
        g.put(f"/api/guest/favorites/{a}")
    assert (_count(db, "guest_match"), _count(db, "favorite")) == (2, 2)

    db.execute(
        text(
            "UPDATE guest_session SET expires_at = now() - interval '1 minute' "
            "WHERE id = (SELECT id FROM guest_session ORDER BY created_at DESC LIMIT 1)"
        )
    )
    db.commit()
    counts = purge_guest_data(db)
    assert counts["matches"] == 1 and counts["favorites"] == 1 and counts["consents_ended"] == 1
    assert (_count(db, "guest_match"), _count(db, "favorite")) == (
        1,
        1,
    )  # the live one is untouched
    assert live.get("/api/guest/matches").json()["count"] == 1
    ended = db.execute(
        text("SELECT count(*) FROM consent_record WHERE withdrawn_at IS NOT NULL")
    ).scalar()
    assert ended == 1
    assert purge_guest_data(db) == {
        "matches": 0,
        "favorites": 0,
        "consents_ended": 0,
        "sessions": 0,
        "downloads_removed": 0,
    }


def test_old_session_rows_are_deleted_but_consent_evidence_is_kept(
    client, owner, make_client, scripted_engine, process, db
):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    add_photo(client, ev["id"], [0])
    process()
    g = make_client()
    enter(g, create_grant(client, ev["id"]))
    selfie(g, [0])

    long_ago = datetime.now(UTC) + timedelta(days=30)  # the sweep "runs" a month later
    counts = purge_guest_data(db, now=long_ago)
    assert counts["sessions"] == 1 and _count(db, "guest_session") == 0
    row = db.execute(text("SELECT guest_session_id, withdrawn_at FROM consent_record")).one()
    assert row.guest_session_id is None and row.withdrawn_at is not None  # evidence survives
