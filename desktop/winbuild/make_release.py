"""Sign a built installer for publishing (run by the person who releases; never by the app).

    python make_release.py INSTALLER.exe VERSION --notes "What changed" [--key PEM] [--out DIR]

Writes next to the installer: latest.json (version, notes, installer name, SHA-256 and size) and
latest.json.sig (Ed25519 signature over the exact bytes of latest.json). Upload all three files to
`<server>/desktop-updates/`. The private key is read from ~/.eventlens-release/release_ed25519.pem by
default and is never printed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

from cryptography.hazmat.primitives import serialization


def build(installer: Path, version: str, notes: str, key_pem: bytes, out: Path) -> tuple[Path, Path]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit("VERSION must look like 1.2.3")
    data = installer.read_bytes()
    manifest = {
        "version": version,
        "released": date.today().isoformat(),
        "notes": notes,
        "installer": {"file": installer.name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)},
    }
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    key = serialization.load_pem_private_key(key_pem, password=None)
    sig = base64.b64encode(key.sign(raw)) + b"\n"
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_bytes(raw)
    (out / "latest.json.sig").write_bytes(sig)
    return out / "latest.json", out / "latest.json.sig"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("installer", type=Path)
    ap.add_argument("version")
    ap.add_argument("--notes", default="")
    ap.add_argument("--key", type=Path, default=Path.home() / ".eventlens-release" / "release_ed25519.pem")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    m, s = build(a.installer, a.version, a.notes, a.key.read_bytes(), a.out or a.installer.parent)
    print(f"wrote {m} and {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
