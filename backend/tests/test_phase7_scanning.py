"""Malware-scanner integration: protocol, policy and fail-closed behaviour.

The scanner here is a small fake `clamd` that speaks the INSTREAM protocol. It proves OUR side
(protocol, quarantine, retry, no publication when the verdict is missing). It does NOT prove that
ClamAV detects anything: no real scanner is installed in this environment (see the runbook)."""

from __future__ import annotations

import socket
import struct
import threading

import pytest
from sqlalchemy import text

from app import scanning
from app.config import get_settings
from tests.conftest import jpeg_bytes, new_event, upload

MARKER = (
    b"AFM-FAKE-MALWARE-MARKER"  # not a real signature and not EICAR (so no antivirus fires here)
)


class FakeClamd:
    def __init__(self, mode: str = "ok"):
        self.mode = mode
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.seen = 0
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                try:
                    self._handle(conn)
                except OSError:
                    pass

    def _read(self, conn, n):
        buf = b""
        while len(buf) < n:
            part = conn.recv(n - len(buf))
            if not part:
                raise OSError("closed")
            buf += part
        return buf

    def _handle(self, conn):
        if self.mode == "hang":
            threading.Event().wait(30)
            return
        assert self._read(conn, 10) == b"zINSTREAM\0"
        data = b""
        while True:
            (n,) = struct.unpack(">I", self._read(conn, 4))
            if n == 0:
                break
            data += self._read(conn, n)
        self.seen += 1
        if self.mode == "drop":
            return  # closes without an answer
        if self.mode == "error":
            conn.sendall(b"INSTREAM size limit exceeded. ERROR\0")
        elif MARKER in data:
            conn.sendall(b"stream: Fake.Test.Signature FOUND\0")
        else:
            conn.sendall(b"stream: OK\0")

    def close(self):
        self.sock.close()


@pytest.fixture
def clamd(monkeypatch):
    servers = []

    def make(mode="ok"):
        srv = FakeClamd(mode)
        servers.append(srv)
        s = get_settings()
        monkeypatch.setattr(s, "malware_scan_mode", "required")
        monkeypatch.setattr(s, "malware_scan_port", srv.port)
        monkeypatch.setattr(s, "malware_scan_timeout_seconds", 2)
        return srv

    yield make
    for s in servers:
        s.close()


def _photo_with(marker: bytes = b"", seed: int = 1) -> bytes:
    return jpeg_bytes(seed) + marker  # trailing bytes after the JPEG end: still a decodable image


def _status(db, asset_id):
    row = db.execute(
        text("SELECT status, failure_code FROM media_asset WHERE id = :i"), {"i": asset_id}
    ).one()
    return tuple(row)


def test_protocol_verdicts(tmp_path, clamd):
    srv = clamd("ok")
    f = tmp_path / "a.bin"
    f.write_bytes(b"harmless" * 100_000)  # several chunks
    assert scanning.scan_file(f).clean
    f.write_bytes(b"x" + MARKER)
    v = scanning.scan_file(f)
    assert not v.clean and v.signature == "Fake.Test.Signature"
    assert srv.seen == 2


@pytest.mark.parametrize("mode", ["error", "drop", "hang"])
def test_every_non_verdict_is_an_error_never_clean(tmp_path, clamd, mode):
    clamd(mode)
    f = tmp_path / "a.bin"
    f.write_bytes(b"harmless")
    with pytest.raises(scanning.ScanUnavailable):
        scanning.scan_file(f)


def test_scanner_down_is_an_error_not_clean(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "malware_scan_mode", "required")
    monkeypatch.setattr(s, "malware_scan_port", 9)  # nothing listens
    monkeypatch.setattr(s, "malware_scan_timeout_seconds", 1)
    f = tmp_path / "a.bin"
    f.write_bytes(b"harmless")
    with pytest.raises(scanning.ScanUnavailable):
        scanning.scan_file(f)


def test_a_clean_photo_is_published_and_the_scanner_was_asked(client, owner, process, db, clamd):
    srv = clamd("ok")
    ev = new_event(client)
    a = upload(client, ev["id"], _photo_with()).json()["id"]
    process()
    assert _status(db, a) == ("ready", None) and srv.seen >= 1


def test_a_flagged_photo_is_quarantined_never_served_and_never_ready(
    client, owner, process, db, clamd, make_client
):
    from tests.guest_support import create_grant, enter

    clamd("ok")
    ev = new_event(client)
    a = upload(client, ev["id"], _photo_with(MARKER)).json()["id"]
    good = upload(client, ev["id"], _photo_with(seed=2)).json()["id"]
    process()
    assert _status(db, a) == ("quarantined", "malware_detected")
    assert _status(db, good)[0] == "ready"  # an unrelated photo is unaffected
    assert client.get(f"/api/assets/{a}/original").status_code == 409
    assert client.get(f"/api/assets/{a}/original/link").status_code == 409
    guest = make_client()
    assert enter(guest, create_grant(client, ev["id"], can_download=True)).status_code == 200
    ids = {x["id"] for x in guest.get("/api/guest/assets").json()["items"]}
    assert a not in ids and good in ids
    assert guest.get(f"/api/guest/assets/{a}/thumb").status_code == 404


@pytest.mark.parametrize("mode", ["error", "drop"])
def test_an_unavailable_scanner_never_publishes_the_photo(client, owner, process, db, clamd, mode):
    clamd(mode)
    ev = new_event(client)
    a = upload(client, ev["id"], _photo_with()).json()["id"]
    for _ in range(get_settings().job_max_attempts + 1):
        db.execute(
            text(
                "UPDATE processing_job SET run_at = now() - interval '1 minute' WHERE state = 'queued'"
            )
        )
        db.commit()
        process()
    status, code = _status(db, a)
    assert status == "failed" and code == "scan_unavailable"  # retried, then failed - never ready


def test_with_scanning_off_nothing_is_scanned_and_the_docs_say_that_is_not_antivirus(
    client, owner, process, db
):
    assert get_settings().malware_scan_mode == "off"
    ev = new_event(client)
    a = upload(client, ev["id"], _photo_with(MARKER)).json()["id"]
    process()
    assert _status(db, a)[0] == "ready"  # image validation alone is not malware detection
    doc = scanning.__doc__
    assert "NOT antivirus" in doc
