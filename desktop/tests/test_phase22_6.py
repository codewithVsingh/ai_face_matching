"""22.6: signed updates, start with Windows, the key store, full RAW development, one running copy.
Synthetic data only; no network, no registry, no real installer is started."""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import types

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from eventlens_desktop import (
    autostart,
    formats,
    instance,
    paths,
    store,
    tokenstore,
    tray,
    updater,
)
from eventlens_desktop import server as srv
from eventlens_desktop.engine import Engine
from winbuild.make_release import build
from tests.imgs import jpeg, write

PORT = 51235
KEY = Ed25519PrivateKey.generate()
PUB = base64.b64encode(KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
INSTALLER = b"MZ" + b"synthetic installer bytes " * 40


def release(tmp_path, version="9.0.0", data=INSTALLER, name="EventLensDesktop-9.0.0-setup.exe", key_pem=PEM):
    f = tmp_path / "rel" / name
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(data)
    m, s = build(f, version, "Better things", key_pem, f.parent)
    return {"latest.json": m.read_bytes(), "latest.json.sig": s.read_bytes(), name: data}


def served(files):
    def handler(req: httpx.Request) -> httpx.Response:
        name = req.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, content=files[name]) if name in files else httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture
def linked_to(monkeypatch):
    store.set_setting("server", "https://studio.example.com")


# ---- the manifest and its signature ------------------------------------------------------------
def test_the_compiled_in_key_is_a_real_ed25519_public_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    Ed25519PublicKey.from_public_bytes(base64.b64decode(updater.PUBLIC_KEY_B64))


def test_a_genuine_manifest_is_read_and_anything_else_is_refused(tmp_path):
    files = release(tmp_path)
    data = updater.verify_manifest(files["latest.json"], files["latest.json.sig"], public_key_b64=PUB)
    assert updater.read_update(data, current="0.2.0").version == "9.0.0"
    # changed after signing
    tampered = files["latest.json"].replace(b"9.0.0", b"9.0.1")
    with pytest.raises(updater.UpdateError, match="not signed by EventLens"):
        updater.verify_manifest(tampered, files["latest.json.sig"], public_key_b64=PUB)
    # signed by someone else
    other = release(tmp_path, key_pem=Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    with pytest.raises(updater.UpdateError, match="not signed by EventLens"):
        updater.verify_manifest(other["latest.json"], other["latest.json.sig"], public_key_b64=PUB)
    # the real compiled-in key does not accept a test key's signature either
    with pytest.raises(updater.UpdateError):
        updater.verify_manifest(files["latest.json"], files["latest.json.sig"])
    for junk in (b"", b"not base64 !!", b"AAAA"):
        with pytest.raises(updater.UpdateError):
            updater.verify_manifest(files["latest.json"], junk, public_key_b64=PUB)


def test_an_older_or_equal_version_is_never_offered(tmp_path):
    for v in ("0.2.0", "0.1.9", "0.0.1"):
        data = json.loads(release(tmp_path, version=v)["latest.json"])
        assert updater.read_update(data, current="0.2.0") is None
    assert updater.read_update(json.loads(release(tmp_path, version="0.10.0")["latest.json"]), current="0.9.0") is not None  # numbers, not text


@pytest.mark.parametrize("name", ["../evil.exe", "sub/evil.exe", "evil.msi", "evil.exe.txt", "C:\\evil.exe", ".exe", ""])
def test_the_installer_name_must_be_a_plain_exe_name(tmp_path, name):
    data = json.loads(release(tmp_path)["latest.json"])
    data["installer"]["file"] = name
    with pytest.raises(updater.UpdateError):
        updater.read_update(data, current="0.2.0")


@pytest.mark.parametrize("patch", [{"sha256": "xyz"}, {"sha256": "A" * 63}, {"size": 0}, {"size": -5}, {"size": 10**10}, {"size": "big"}])
def test_the_numbers_must_be_sane(tmp_path, patch):
    data = json.loads(release(tmp_path)["latest.json"])
    data["installer"].update(patch)
    with pytest.raises(updater.UpdateError):
        updater.read_update(data, current="0.2.0")


# ---- asking the server, downloading, installing -------------------------------------------------
def test_check_needs_a_linked_server_and_refuses_plain_http_elsewhere(tmp_path):
    with pytest.raises(updater.UpdateError, match="Link this computer"):
        updater.check()
    store.set_setting("server", "http://studio.example.com")
    with pytest.raises(updater.UpdateError, match="Link this computer"):
        updater.check()
    store.set_setting("server", "http://127.0.0.1:8000")
    assert updater.base_url() == "http://127.0.0.1:8000/desktop-updates"


def test_check_finds_a_signed_update_and_says_nothing_when_there_is_none(tmp_path, linked_to):
    files = release(tmp_path)
    got = updater.check(transport=served(files), public_key_b64=PUB)
    assert got.version == "9.0.0" and got.size == len(INSTALLER)
    assert updater.check(transport=served({}), public_key_b64=PUB) is None  # nothing published
    broken = dict(files, **{"latest.json.sig": b"AAAA"})
    with pytest.raises(updater.UpdateError):
        updater.check(transport=served(broken), public_key_b64=PUB)

    def down(req):
        raise httpx.ConnectError("no network")

    with pytest.raises(updater.UpdateError, match="could not be reached"):
        updater.check(transport=httpx.MockTransport(down), public_key_b64=PUB)


def test_a_download_is_kept_only_when_size_and_hash_match(tmp_path, linked_to):
    files = release(tmp_path)
    up = updater.read_update(json.loads(files["latest.json"]), current="0.2.0")
    done = updater.download(up, transport=served(files))
    assert done.read_bytes() == INSTALLER and not list(updater.updates_dir().glob("*.part"))
    done.unlink()
    # swapped bytes of the same length
    swapped = dict(files, **{up.file: b"X" * len(INSTALLER)})
    with pytest.raises(updater.UpdateError, match="does not match"):
        updater.download(up, transport=served(swapped))
    # longer than announced: stopped early
    longer = dict(files, **{up.file: INSTALLER + b"more"})
    with pytest.raises(updater.UpdateError, match="larger than announced"):
        updater.download(up, transport=served(longer))
    # shorter
    with pytest.raises(updater.UpdateError, match="does not match"):
        updater.download(up, transport=served(dict(files, **{up.file: INSTALLER[:-3]})))
    assert not list(updater.updates_dir().iterdir())  # nothing half-written is left behind


def test_the_installer_is_checked_again_just_before_it_starts(tmp_path, linked_to):
    files = release(tmp_path)
    up = updater.read_update(json.loads(files["latest.json"]), current="0.2.0")
    f = updater.download(up, transport=served(files))
    ran = []
    with pytest.raises(updater.UpdateError, match="development run"):
        updater.install(up, run=ran.append, frozen=False)
    f.write_bytes(b"Y" * len(INSTALLER))  # replaced on disk after the download was verified
    with pytest.raises(updater.UpdateError, match="changed"):
        updater.install(up, run=ran.append, frozen=True)
    assert ran == [] and not f.exists()
    f = updater.download(up, transport=served(files))
    updater.install(up, run=ran.append, frozen=True)
    assert ran[0][0] == str(f) and "/SILENT" in ran[0] and "/CLOSEAPPLICATIONS" in ran[0]


def test_release_files_are_written_for_the_updater(tmp_path):
    files = release(tmp_path)
    m = json.loads(files["latest.json"])
    assert m["installer"] == {"file": "EventLensDesktop-9.0.0-setup.exe", "sha256": hashlib.sha256(INSTALLER).hexdigest(), "size": len(INSTALLER)}


# ---- the screens' API -------------------------------------------------------------------------
@pytest.fixture
def rt(server, monkeypatch):
    monkeypatch.setattr(tokenstore, "_keyring", lambda: None)
    eng = Engine(client_factory=lambda: None, sleep=lambda s: None, scan_every=0, settle=0)
    return srv.Runtime(eng, PORT)


@pytest.fixture
def web(rt):
    c = TestClient(srv.build_app(rt), base_url=f"http://127.0.0.1:{PORT}")
    assert c.get(f"/?k={rt.secret}", follow_redirects=False).status_code == 303
    return c


def post(c, path, body=None):
    return c.post(path, json=body, headers={"Origin": f"http://127.0.0.1:{PORT}"})


def test_update_flow_through_the_screens(web, rt, tmp_path, linked_to, monkeypatch):
    monkeypatch.setattr(updater, "PUBLIC_KEY_B64", PUB)
    files = release(tmp_path)
    rt.transport = served(files)
    started = []
    rt.run_installer = started.append
    rt.quit = lambda: started.append("quit")
    assert web.get("/api/update").json()["found"] is None
    assert post(web, "/api/update/download").status_code == 409  # nothing to download yet
    s = post(web, "/api/update/check").json()
    assert s["found"]["version"] == "9.0.0" and not s["ready"] and s["error"] is None
    assert post(web, "/api/update/install").status_code == 409  # not downloaded yet
    assert post(web, "/api/update/download").json()["ready"] is True
    assert post(web, "/api/update/install").json() == {"ok": True}
    assert started[0][0].endswith("EventLensDesktop-9.0.0-setup.exe")


def test_a_bad_update_shows_a_sentence_and_installs_nothing(web, rt, tmp_path, linked_to, monkeypatch):
    monkeypatch.setattr(updater, "PUBLIC_KEY_B64", PUB)
    files = release(tmp_path)
    rt.transport = served(dict(files, **{"latest.json": files["latest.json"].replace(b"Better", b"Worse")}))
    s = post(web, "/api/update/check").json()
    assert s["found"] is None and "not signed by EventLens" in s["error"]
    assert post(web, "/api/update/install").status_code == 409


def test_start_with_windows_toggles_one_value(web, rt):
    class Key:
        def __init__(self, store_): self.s = store_
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class Reg:
        HKEY_CURRENT_USER, KEY_READ, KEY_SET_VALUE, REG_SZ = 1, 2, 3, 4

        def __init__(self): self.values = {}
        def OpenKey(self, root, path, res, acc):
            if path != autostart.RUN_KEY: raise OSError
            return Key(self.values)
        CreateKeyEx = OpenKey
        def QueryValueEx(self, k, name):
            if name not in self.values: raise FileNotFoundError
            return (self.values[name], 1)
        def SetValueEx(self, k, name, res, typ, val): self.values[name] = val
        def DeleteValue(self, k, name):
            if name not in self.values: raise FileNotFoundError
            del self.values[name]

    reg = Reg()
    rt.registry = reg
    assert web.get("/api/update").json()["startup"] == {"supported": True, "enabled": False}
    assert post(web, "/api/startup", {"enabled": True}).json()["startup"]["enabled"] is True
    assert list(reg.values) == [autostart.VALUE] and "--background" in reg.values[autostart.VALUE]
    assert post(web, "/api/startup", {"enabled": False}).json()["startup"]["enabled"] is False and reg.values == {}
    assert post(web, "/api/startup", {"enabled": False}).status_code == 200  # already off: no error


# ---- the key store ------------------------------------------------------------------------------
def test_a_key_in_a_file_moves_to_the_credential_store_when_it_becomes_available(monkeypatch):
    monkeypatch.setattr(tokenstore, "_keyring", lambda: None)
    tokenstore.save("tok-moves")
    assert tokenstore._file().exists()
    kept = {}
    fake = types.SimpleNamespace(
        set_password=lambda s, a, t: kept.__setitem__((s, a), t), get_password=lambda s, a: kept.get((s, a)),
        delete_password=lambda s, a: kept.pop((s, a), None))
    monkeypatch.setattr(tokenstore, "_keyring", lambda: fake)
    assert tokenstore.load() == "tok-moves"
    assert kept == {(tokenstore.SERVICE, tokenstore.ACCOUNT): "tok-moves"} and not tokenstore._file().exists()
    assert tokenstore.load() == "tok-moves"
    assert tokenstore.backend_name() == "Windows Credential Manager"


def test_a_failing_credential_store_keeps_the_file(monkeypatch):
    monkeypatch.setattr(tokenstore, "_keyring", lambda: None)
    tokenstore.save("tok-stays")

    def boom(*a):
        raise RuntimeError("locked")

    fake = types.SimpleNamespace(set_password=boom, get_password=lambda s, a: None, delete_password=boom)
    monkeypatch.setattr(tokenstore, "_keyring", lambda: fake)
    assert tokenstore.load() == "tok-stays" and tokenstore._file().exists()


# ---- RAW ---------------------------------------------------------------------------------------
def test_raw_is_developed_in_full_when_the_decoder_is_there_and_falls_back_when_it_fails(tmp_path, monkeypatch):
    raw = tmp_path / "IMG_1.CR2"
    # a RAW file that holds a preview JPEG, as the existing preview path expects
    raw.write_bytes(b"II*\x00" + jpeg(3, size=(900, 600)) + b"tail")
    st = raw.stat()
    monkeypatch.setattr(formats, "raw_decoder_available", lambda: True)
    monkeypatch.setattr(formats, "raw_developed", lambda p, quality=92: jpeg(5, size=(1800, 1200)))
    full = formats.prepare(raw, st.st_size, st.st_mtime)
    assert "full-size" in full.note and full.path.read_bytes() == jpeg(5, size=(1800, 1200))

    def broken(p, quality=92):
        raise RuntimeError("unsupported camera")

    monkeypatch.setattr(formats, "raw_developed", broken)
    raw2 = tmp_path / "IMG_2.CR2"
    raw2.write_bytes(b"II*\x00" + jpeg(4, size=(900, 600)) + b"tail")
    st2 = raw2.stat()
    fallback = formats.prepare(raw2, st2.st_size, st2.st_mtime)
    assert "preview" in fallback.note and fallback.path.exists()
    store.set_setting("raw_full", False)  # the person turned it off
    monkeypatch.setattr(formats, "raw_developed", lambda p, quality=92: pytest.fail("must not run"))
    off = formats.prepare(raw, st.st_size, st.st_mtime)
    assert "preview" in off.note and off.path != full.path
    assert raw.read_bytes().startswith(b"II*")  # the original is untouched


def test_without_the_decoder_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(formats, "raw_decoder_available", lambda: False)
    assert formats.raw_full_wanted() is False


# ---- one copy, icon, folders ------------------------------------------------------------------------
@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutex")
def test_a_second_copy_is_told_to_open_the_first():
    assert instance.acquire() is True
    try:
        assert instance.acquire() is False
    finally:
        instance.release()
    assert instance.acquire() is True
    instance.release()


def test_running_link_is_only_given_for_a_copy_that_answers():
    assert instance.running_link() is None
    instance.publish(1, "secret-not-listening")
    assert instance.running_link() is None  # nothing listens on port 1
    instance.forget()
    assert not instance._file().exists()


def test_the_icon_menu_follows_the_pause_state():
    paused = [False]
    t = tray.Tray(open_ui=lambda: None, toggle_pause=lambda: paused.__setitem__(0, not paused[0]), is_paused=lambda: paused[0],
                  check_updates=lambda: None, quit_app=lambda: None, version="0.2.0")
    assert t.menu_labels()[1] == "Pause uploads"
    paused[0] = True
    assert t.menu_labels()[1] == "Resume uploads" and "Version 0.2.0" in t.menu_labels()


def test_a_folder_stopped_and_added_again_keeps_its_counts(web, rt, server, photos):
    post(web, "/api/connect", {"server": "http://127.0.0.1:8000", "code": "GOOD-CODE12"})
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    write(photos / "b.jpg", jpeg(2, size=(300, 200)))
    body = {"path": str(photos), "event_id": "ev-1", "event_name": "Wedding"}
    fid = post(web, "/api/folders", body).json()["id"]
    assert post(web, f"/api/folders/{fid}/scan").json()["queued"] == 2
    with store.db() as c:
        c.execute("UPDATE job SET state = 'done'")
    assert web.get("/api/folders").json()[0]["done"] == 2
    web.delete(f"/api/folders/{fid}", headers={"Origin": f"http://127.0.0.1:{PORT}"})
    fid2 = post(web, "/api/folders", body).json()["id"]
    post(web, f"/api/folders/{fid2}/scan")
    assert [(j["state"]) for j in store.rows("SELECT state FROM job")] == ["done", "done"]  # nothing is uploaded twice
    row = web.get("/api/folders").json()[0]
    assert (row["queued_total"], row["done"]) == (2, 2)  # was "0 of 0" before


def test_the_version_is_one_number():
    assert updater.parse_version(paths.VERSION) >= (0, 2, 0)
