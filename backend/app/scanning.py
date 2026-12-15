"""Malware-scanner integration (Phase 7): ClamAV's `clamd` INSTREAM protocol, no new dependency.

Policy
* `AFM_MALWARE_SCAN_MODE=off` (default): nothing is scanned. Image validation (`imagepolicy`) is
  NOT antivirus: it proves the bytes are a decodable, bounded image, not that they are harmless.
* `required`: every original is scanned by the worker BEFORE derivatives are made and before the
  photo can become `ready`. A detection quarantines the photo (`status=quarantined`,
  `failure_code=malware_detected`, never served, original not downloadable). If the scanner is
  down, slow, or answers anything unexpected, the job fails and is retried; after the last retry
  the photo is `failed` (code `scan_unavailable`) - never published. "Cannot scan" is not "clean".

The scanner is an external daemon (ClamAV is GPL-2.0 and is run as a separate service, nothing of it
is linked into this project). See docs/runbooks/PHASE_07_MALWARE_SCANNING.md.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings

CHUNK = 64 * 1024


class ScanUnavailable(RuntimeError):
    """The scanner could not give a verdict. Always treated as 'not clean'."""

    code = "scan_unavailable"


@dataclass(frozen=True)
class ScanVerdict:
    clean: bool
    signature: str | None = None


def enabled() -> bool:
    return get_settings().malware_scan_mode == "required"


def scan_file(path: Path) -> ScanVerdict:
    s = get_settings()
    size = path.stat().st_size
    if size > s.malware_scan_max_bytes:
        raise ScanUnavailable("file is larger than the scanner limit")
    try:
        with socket.create_connection(
            (s.malware_scan_host, s.malware_scan_port), timeout=s.malware_scan_timeout_seconds
        ) as sock:
            sock.settimeout(s.malware_scan_timeout_seconds)
            sock.sendall(b"zINSTREAM\0")
            with path.open("rb") as f:
                while chunk := f.read(CHUNK):
                    sock.sendall(struct.pack(">I", len(chunk)) + chunk)
            sock.sendall(struct.pack(">I", 0))
            reply = b""
            while not reply.endswith(b"\0") and len(reply) < 4096:
                part = sock.recv(1024)
                if not part:
                    break
                reply += part
    except (OSError, TimeoutError) as exc:
        raise ScanUnavailable(f"scanner unreachable ({type(exc).__name__})") from None
    text = reply.rstrip(b"\0\n").decode("utf-8", "replace")
    if text.endswith("OK"):
        return ScanVerdict(clean=True)
    if text.endswith("FOUND"):
        name = text.removeprefix("stream:").removesuffix("FOUND").strip()
        return ScanVerdict(clean=False, signature=name[:120] or "unknown")
    raise ScanUnavailable("scanner returned an error or an unknown answer")
