"""Signed updates (22.6).

The server publishes two small files next to the installer: `latest.json` (the manifest) and
`latest.json.sig` (an Ed25519 signature over the exact bytes of the manifest). This app trusts one public
key, compiled in below. An update is offered only when

  1. the signature over the manifest verifies,
  2. the version is newer than the one running (a replayed older manifest is refused),
  3. the installer file name is a plain name (no folders), and
  4. the downloaded installer has the size and SHA-256 the signed manifest names.

The SHA-256 is checked again immediately before the installer is started. Nothing is ever run that failed
one of these checks, and a failed check never touches the installed app. The installer is only started
when the person presses "Install", and only by the installed app (not by a development run).
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from eventlens_desktop import paths, store

# The release signing key's public half. The private half is held by the owner outside the repository
# (see desktop/winbuild/README.md). Replace this value to rotate the key.
PUBLIC_KEY_B64 = "X3rZV8MAnXsoyx8lyWPDn/8NAAwNJGHa1dS1tETMxT4="
MAX_MANIFEST = 64 * 1024
MAX_INSTALLER = 400 * 1024 * 1024
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.exe$")


class UpdateError(Exception):
    """Why an update was not offered or not installed. The message is safe to show."""


@dataclass
class Update:
    version: str
    notes: str
    file: str
    sha256: str
    size: int


def parse_version(v: str) -> tuple[int, ...]:
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", v.strip())
    if not m:
        raise UpdateError("The update information is not valid.")
    return tuple(int(x) for x in m.groups())


def verify_manifest(manifest: bytes, signature_b64: bytes, *, public_key_b64: str | None = None) -> dict:
    """The manifest as a dict, only if the signature is genuine."""
    if len(manifest) > MAX_MANIFEST:
        raise UpdateError("The update information is too large.")
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64 or PUBLIC_KEY_B64))
        key.verify(base64.b64decode(signature_b64.strip(), validate=True), manifest)
    except (InvalidSignature, ValueError):
        raise UpdateError("The update information is not signed by EventLens, so it was ignored.") from None
    try:
        data = json.loads(manifest)
        return data if isinstance(data, dict) else {}
    except ValueError:
        raise UpdateError("The update information is not valid.") from None


def read_update(data: dict, current: str | None = None) -> Update | None:
    """The offered update, or None when this app is already up to date."""
    current = current or paths.VERSION
    try:
        version, inst = str(data["version"]), data["installer"]
        file, sha, size = str(inst["file"]), str(inst["sha256"]).lower(), int(inst["size"])
    except (KeyError, TypeError, ValueError):
        raise UpdateError("The update information is not valid.") from None
    if parse_version(version) <= parse_version(current):
        return None
    if not _NAME.fullmatch(file):
        raise UpdateError("The update information is not valid.")
    if not re.fullmatch(r"[0-9a-f]{64}", sha) or not 0 < size <= MAX_INSTALLER:
        raise UpdateError("The update information is not valid.")
    return Update(version=version, notes=str(data.get("notes", ""))[:2000], file=file, sha256=sha, size=size)


def base_url() -> str | None:
    """Where updates are published: the setting, else the linked server's /desktop-updates folder."""
    explicit = store.get_setting("update_url")
    server = explicit or (f"{store.get_setting('server')}/desktop-updates" if store.get_setting("server") else None)
    if not server:
        return None
    u = urlparse(server)
    local = (u.hostname or "") in ("localhost", "127.0.0.1", "::1")
    if u.scheme not in ("http", "https") or not u.netloc or (u.scheme == "http" and not local):
        return None
    return server.rstrip("/")


def check(*, transport=None, public_key_b64: str | None = None) -> Update | None:
    """Ask the server whether a newer version exists. Raises UpdateError with a sentence to show."""
    base = base_url()
    if base is None:
        raise UpdateError("Link this computer to your EventLens server first; updates come from there.")
    try:
        with httpx.Client(timeout=httpx.Timeout(20.0, connect=8.0), transport=transport, follow_redirects=False,
                          headers={"User-Agent": f"EventLensDesktop/{paths.VERSION}"}) as http:
            m = http.get(f"{base}/latest.json")
            s = http.get(f"{base}/latest.json.sig")
    except httpx.HTTPError:
        raise UpdateError("The update server could not be reached.") from None
    if m.status_code == 404:
        return None
    if m.status_code != 200 or s.status_code != 200:
        raise UpdateError("The update server did not answer as expected.")
    return read_update(verify_manifest(m.content, s.content, public_key_b64=public_key_b64))


def updates_dir() -> Path:
    p = paths.cache_dir() / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(update: Update, *, transport=None) -> Path:
    """Fetch the installer next to the signed numbers and keep it only if size and SHA-256 match."""
    base = base_url()
    if base is None:
        raise UpdateError("Link this computer to your EventLens server first.")
    final = updates_dir() / update.file
    part = final.with_suffix(".part")
    got = 0
    h = hashlib.sha256()
    try:
        with httpx.Client(timeout=httpx.Timeout(120.0, connect=8.0), transport=transport, follow_redirects=False) as http, \
                http.stream("GET", f"{base}/{update.file}") as r:
            if r.status_code != 200:
                raise UpdateError("The installer could not be downloaded.")
            with part.open("wb") as out:
                for chunk in r.iter_bytes(1024 * 256):
                    got += len(chunk)
                    if got > update.size:
                        raise UpdateError("The downloaded installer is larger than announced, so it was discarded.")
                    h.update(chunk)
                    out.write(chunk)
    except httpx.HTTPError:
        with contextlib.suppress(OSError):
            part.unlink()
        raise UpdateError("The download was interrupted. Try again.") from None
    except UpdateError:
        with contextlib.suppress(OSError):
            part.unlink()
        raise
    if got != update.size or h.hexdigest() != update.sha256:
        with contextlib.suppress(OSError):
            part.unlink()
        raise UpdateError("The downloaded installer does not match the signed update information, so it was discarded.")
    part.replace(final)
    return final


def install(update: Update, *, run=None, frozen: bool | None = None) -> None:
    """Start the verified installer. The installer closes this app and starts the new one."""
    if not (getattr(sys, "frozen", False) if frozen is None else frozen):
        raise UpdateError("Updates are installed by the installed app. This is a development run.")
    f = updates_dir() / update.file
    if not f.is_file() or f.stat().st_size != update.size or _sha256(f) != update.sha256:
        with contextlib.suppress(OSError):
            f.unlink()
        raise UpdateError("The downloaded installer is missing or changed, so it was not started. Download it again.")
    (run or _start)([str(f), "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS", "/NOCANCEL"])


def _start(cmd: list[str]) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(cmd, close_fds=True, creationflags=flags)  # a file verified above


def forget_old(keep: str | None = None) -> None:
    """Remove installers left over from earlier updates."""
    for f in updates_dir().iterdir():
        if f.name != keep:
            with contextlib.suppress(OSError):
                f.unlink()
