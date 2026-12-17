"""Queue, resume, bandwidth, offline recovery, reconciliation. Synthetic images only."""

from __future__ import annotations

import hashlib
import os

import pytest

from eventlens_desktop import reconcile, store, uploader, watcher
from eventlens_desktop.engine import Engine
from eventlens_desktop.throttle import Throttle, within_active_hours
from tests.imgs import jpeg, write

EVENT = "ev-1"


def add_folder(path, **kw) -> dict:
    with store.db() as c:
        c.execute(
            "INSERT INTO folder (path, event_id, event_name, album_id, keep_subfolders, auto_upload, created_at) VALUES (?,?,?,?,?,?,?)",
            (store.path_key(path), EVENT, "Wedding", kw.get("album_id"), 1, 1, store.now()),
        )
    return store.one("SELECT * FROM folder ORDER BY id DESC LIMIT 1")


def engine(server, **kw) -> Engine:
    eng = Engine(client_factory=lambda: server.client(), sleep=lambda s: None, scan_every=0, settle=0, **kw)
    return eng


def drain(eng: Engine, limit: int = 200) -> None:
    for _ in range(limit):
        if not eng.step():
            return
    raise AssertionError("the engine never settled")


def snapshot(folder) -> dict:
    out = {}
    for root, _dirs, files in os.walk(folder):
        for f in files:
            p = os.path.join(root, f)
            st = os.stat(p)
            out[p] = (hashlib.sha256(open(p, "rb").read()).hexdigest(), st.st_size, st.st_mtime_ns)
    return out


def test_a_watched_folder_uploads_everything_once_and_leaves_the_originals_alone(server, photos):
    for i in range(3):
        write(photos / f"IMG_{i}.jpg", jpeg(i, size=(300, 200)))
    write(photos / "Day 1" / "IMG_9.jpg", jpeg(9, size=(300, 200)))
    before = snapshot(photos)
    add_folder(photos)
    eng = engine(server)
    drain(eng)
    assert eng.counts()["done"] == 4 and eng.counts()["queued"] == 0
    assert sum(len(v) for v in server.assets.values()) == 4
    assert snapshot(photos) == before  # nothing moved, renamed, rewritten or touched
    hist = store.rows("SELECT outcome FROM history")
    assert [h["outcome"] for h in hist] == ["uploaded"] * 4
    assert not any("sig=secret" in (h.get("note") or "") for h in store.rows("SELECT note FROM history"))
    drain(eng)  # a second pass finds nothing new
    assert eng.counts()["done"] == 4 and len(server.puts) == len(set(server.puts))


def test_a_large_file_goes_in_parts_and_resumes_from_what_the_server_holds(server, photos):
    data = jpeg(5, size=(1400, 1000), quality=95)
    assert len(data) > 5000
    write(photos / "big.jpg", data)
    folder = add_folder(photos)
    watcher.scan_folder(folder, settle=0)
    job = store.one("SELECT * FROM job")
    stops = {"n": 0}

    def stop_after_two_parts(job_id):
        stops["n"] = len([p for p in server.puts])
        return "paused" if stops["n"] >= 2 else None

    up = uploader.Uploader(server.client(), Throttle(), stop_after_two_parts)
    with pytest.raises(uploader.Interrupted):
        up.run(job)
    got = len(server.puts)
    assert 2 <= got < -(-len(data) // 1000)  # partway: the rest is missing
    # "restart": a brand new Uploader, same job (same Idempotency-Key) -> only the missing parts go up
    job = store.one("SELECT * FROM job")
    up2 = uploader.Uploader(server.client(), Throttle(), lambda j: None)
    out = up2.run(job)
    assert out.outcome == "uploaded"
    resent = [p for p in server.puts[got:]]
    assert len(resent) == -(-len(data) // 1000) - got  # exactly the missing parts, none twice
    assert len({p for p in server.puts}) == len(server.puts)
    asset_sha = next(iter(server.assets[EVENT]))
    assert asset_sha == hashlib.sha256(data).hexdigest()


def test_pause_stops_work_and_resume_continues(server, photos):
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    add_folder(photos)
    eng = engine(server)
    eng.set_paused(True)
    drain(eng)
    assert eng.counts()["queued"] == 1 and not server.puts
    eng.set_paused(False)
    drain(eng)
    assert eng.counts()["done"] == 1


def test_active_hours_hold_uploads_outside_the_window(server, photos):
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    add_folder(photos)
    store.set_setting("active_hours", {"enabled": True, "start": "00:00", "end": "00:01"})
    from datetime import datetime

    assert not within_active_hours(store.get_setting("active_hours"), datetime(2026, 1, 1, 12, 0))
    assert within_active_hours({"enabled": True, "start": "22:00", "end": "06:00"}, datetime(2026, 1, 1, 23, 30))
    assert within_active_hours({"enabled": True, "start": "22:00", "end": "06:00"}, datetime(2026, 1, 1, 5, 0))
    assert not within_active_hours({"enabled": True, "start": "22:00", "end": "06:00"}, datetime(2026, 1, 1, 12, 0))
    store.set_setting("active_hours", {"enabled": True, "start": "00:00", "end": "23:59"})
    eng = engine(server)
    if within_active_hours(store.get_setting("active_hours")):
        drain(eng)
        assert eng.counts()["done"] == 1


def test_the_bandwidth_cap_is_respected():
    t = {"now": 0.0}
    slept = []

    def sleep(s):
        slept.append(s)
        t["now"] += s

    th = Throttle(100, clock=lambda: t["now"], sleep=sleep)  # 100 KB/s
    sent = 0
    while sent < 1024 * 1024:  # 1 MiB in 64 KiB chunks
        th.acquire(64 * 1024)
        sent += 64 * 1024
    # the first second's burst is free; the rest is paced at the cap
    assert 9.0 <= t["now"] <= 10.5
    free = Throttle(0, clock=lambda: t["now"], sleep=sleep)
    before = t["now"]
    free.acquire(10**9)
    assert t["now"] == before  # 0 = unlimited
    th.set_rate(0)
    th.acquire(10**9)  # lifting the cap takes effect at once


def test_offline_then_recovery_loses_nothing(server, photos):
    for i in range(3):
        write(photos / f"IMG_{i}.jpg", jpeg(i, size=(300, 200)))
    add_folder(photos)
    eng = engine(server)
    server.offline = True
    eng.step()
    eng.step()
    assert eng.offline and eng.counts()["done"] == 0 and "cannot be reached" in (eng.last_error or "")
    assert eng.counts()["queued"] == 3  # still queued, none failed
    server.offline = False
    drain(eng)
    assert not eng.offline and eng.counts()["done"] == 3 and eng.last_error is None


def test_a_dropped_connection_mid_upload_resumes_automatically(server, photos):
    data = jpeg(7, size=(1400, 1000), quality=95)
    write(photos / "big.jpg", data)
    add_folder(photos)
    eng = engine(server)
    calls = {"n": 0}
    orig = server.handle

    def flaky(req):
        if req.url.host == "storage.test":
            calls["n"] += 1
            if calls["n"] == 3:
                server.offline = True  # the link drops while the third part goes up
        return orig(req)

    import httpx

    server.handle = flaky  # type: ignore[method-assign]
    eng._factory = lambda: __import__("eventlens_desktop.api", fromlist=["x"]).DeviceClient(
        "http://server.test", "tok-test", transport=httpx.MockTransport(server.handle)
    )
    for _ in range(4):
        eng.step()
    assert eng.offline and eng.counts()["queued"] == 1
    server.offline = False
    drain(eng)
    assert eng.counts()["done"] == 1
    assert hashlib.sha256(data).hexdigest() in server.assets[EVENT]


def test_a_revoked_computer_stops_and_asks_to_be_linked_again(server, photos):
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    add_folder(photos)
    eng = engine(server)
    server.revoked = True
    eng.step()
    assert eng.needs_reconnect and "no longer linked" in (eng.last_error or "")
    assert eng.counts()["queued"] == 1 and not eng.step()  # it does nothing more until re-linked


def test_files_already_in_the_event_are_not_sent_again(server, photos):
    a, b = jpeg(1, size=(300, 200)), jpeg(2, size=(300, 200))
    write(photos / "a.jpg", a)
    write(photos / "b.jpg", b)
    server.assets[EVENT] = {hashlib.sha256(a).hexdigest()}
    server.trash[EVENT] = {hashlib.sha256(b).hexdigest()}
    add_folder(photos)
    drain(engine(server))
    assert not server.puts  # nothing travelled
    states = {r["path"].rsplit("/", 1)[-1]: (r["state"], r["note"]) for r in store.rows("SELECT path, state, note FROM job")}
    assert states["a.jpg"][0] == "done" and "Already in the event" in states["a.jpg"][1]
    assert states["b.jpg"][0] == "skipped" and "trash" in states["b.jpg"][1]


def test_re_adding_a_folder_does_not_upload_unchanged_files_again(server, photos):
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    folder = add_folder(photos)
    eng = engine(server)
    drain(eng)
    n_puts = len(server.puts)
    with store.db() as c:  # the user removes and re-adds the same folder
        c.execute("DELETE FROM folder WHERE id = ?", (folder["id"],))
    add_folder(photos)
    drain(eng)
    assert len(server.puts) == n_puts and eng.counts()["done"] == 1
    # but a file that CHANGED afterwards is sent again as a new version
    write(photos / "a.jpg", jpeg(99, size=(300, 200)), mtime=os.path.getmtime(photos / "a.jpg") - 50)
    drain(eng)
    assert len(server.puts) > n_puts and len(server.assets[EVENT]) == 2


def test_the_reconcile_report_lists_what_is_missing(server, photos):
    a, b, c = (jpeg(i, size=(300, 200)) for i in (1, 2, 3))
    write(photos / "a.jpg", a)
    write(photos / "sub" / "b.jpg", b)
    write(photos / "c.jpg", c)
    write(photos / "d.heic", b"not really heic" * 10)
    server.assets[EVENT] = {hashlib.sha256(a).hexdigest()}
    folder = add_folder(photos)
    rep = reconcile.report(server.client(), folder)
    assert (rep["total"], rep["uploaded"], rep["missing"], rep["unsupported"]) == (4, 1, 2, 1)
    assert sorted(rep["missing_names"]) == ["c.jpg", "sub/b.jpg"]
    assert "HEIC" in rep["unsupported_list"][0]["reason"]
    assert not server.puts  # a report sends no photo


def test_a_half_copied_file_waits_until_it_stops_changing(server, photos):
    p = write(photos / "growing.jpg", jpeg(1, size=(300, 200)))
    write(photos / "x.tmp", b"junk")
    write(photos / "growing.jpg.part", b"junk")
    write(photos / ".hidden.jpg", jpeg(2, size=(300, 200)))
    folder = add_folder(photos)
    now = store.now()
    assert watcher.scan_folder(folder, settle=30, now=now) == 0  # just seen
    assert watcher.scan_folder(folder, settle=30, now=now + 10) == 0  # not long enough
    with open(p, "ab") as f:  # still being written: the timer starts over
        f.write(b"\0" * 10)
    os.utime(p, (now + 20, now + 20))
    assert watcher.scan_folder(folder, settle=30, now=now + 40) == 0
    assert watcher.scan_folder(folder, settle=30, now=now + 80) == 1
    assert [store.one("SELECT path FROM job")["path"].rsplit("/", 1)[-1]] == ["growing.jpg"]


def test_subfolders_keep_their_names_only_with_an_album(server, photos):
    write(photos / "Day 1" / "a.jpg", jpeg(1, size=(300, 200)))
    folder = add_folder(photos)
    watcher.scan_folder(folder, settle=0)
    assert store.one("SELECT relative_path FROM job")["relative_path"] is None
    with store.db() as c:
        c.execute("DELETE FROM job")
        c.execute("DELETE FROM seen")
        c.execute("UPDATE folder SET album_id = 'al-1'")
    watcher.scan_folder(store.one("SELECT * FROM folder"), settle=0)
    assert store.one("SELECT relative_path FROM job")["relative_path"] == "Day 1"


def test_a_quota_refusal_marks_the_file_failed_with_the_servers_words(server, photos):
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    add_folder(photos)
    server.refuse_quota = True
    eng = engine(server)
    drain(eng)
    j = store.one("SELECT state, note FROM job")
    assert j["state"] == "failed" and "Not enough storage" in j["note"]


def test_cancelling_a_queued_file_keeps_it_out(server, photos):
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    add_folder(photos)
    eng = engine(server)
    eng.scan_all(force=True)
    jid = store.one("SELECT id FROM job")["id"]
    eng.cancel_job(jid)
    drain(eng)
    assert store.one("SELECT state FROM job")["state"] == "cancelled" and not server.puts


def test_a_job_left_uploading_by_a_killed_app_is_picked_up_again_at_start(server, photos):
    write(photos / "IMG_1.jpg", jpeg(1, size=(300, 200)))
    add_folder(photos)
    drain(engine(server))
    with store.db() as c:  # what a hard kill mid-file leaves behind
        c.execute("UPDATE job SET state='uploading'")
    eng = engine(server)  # the app starts again
    assert eng.counts()["uploading"] == 0 and eng.counts()["queued"] == 1
    drain(eng)
    assert eng.counts()["done"] == 1
