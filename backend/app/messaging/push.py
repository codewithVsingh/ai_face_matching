"""Web push (RFC 8030/8291/8292), with `cryptography` only.

The browser gives an address at its maker's push service and two keys; the message is encrypted for
that browser, and the request is signed with this server's VAPID key. Only the known push services are
accepted as addresses, so a subscription cannot make the server call somewhere else."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings
from app.mailer import MailError

PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
PUSH_SUFFIXES = (".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
RECORD_SIZE = 4096
TTL_SECONDS = 24 * 3600
_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def private_key() -> ec.EllipticCurvePrivateKey | None:
    s = get_settings()
    if s.vapid_private_key:
        return ec.derive_private_key(int.from_bytes(unb64(s.vapid_private_key), "big"), ec.SECP256R1())
    if s.env not in ("dev", "test"):
        return None
    seed = int.from_bytes(hashlib.sha256(f"vapid|{s.secret_key}".encode()).digest(), "big")
    return ec.derive_private_key(seed % (_ORDER - 1) + 1, ec.SECP256R1())


def _raw_public(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key() -> str | None:
    key = private_key()
    return b64(_raw_public(key.public_key())) if key else None


def new_private_key() -> str:
    """For `python -m app.cli messaging vapid`."""
    number = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
    return b64(number.to_bytes(32, "big"))


def allowed_endpoint(url: str) -> bool:
    if not url or len(url) > 1000:
        return False
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.port not in (None, 443):
        return False
    return host in PUSH_HOSTS or host.endswith(PUSH_SUFFIXES)


def valid_keys(p256dh: str, auth: str) -> bool:
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))
        return len(unb64(auth)) == 16
    except (ValueError, TypeError):
        return False


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(
    payload: bytes,
    p256dh: str,
    auth: str,
    *,
    salt: bytes | None = None,
    sender: ec.EllipticCurvePrivateKey | None = None,
) -> bytes:
    """RFC 8291 `aes128gcm` body. `salt` and `sender` are fixed only by the RFC test."""
    salt = salt or os.urandom(16)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    receiver_raw = unb64(p256dh)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver_raw)
    sender_raw = _raw_public(sender.public_key())
    shared = sender.exchange(ec.ECDH(), receiver)
    ikm = _hkdf(unb64(auth), shared, b"WebPush: info\x00" + receiver_raw + sender_raw, 32)
    key = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    sealed = AESGCM(key).encrypt(nonce, payload + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_raw)]) + sender_raw
    return header + sealed


def vapid_header(endpoint: str) -> str:
    key = private_key()
    if key is None:
        raise MailError("not_configured", permanent=True)
    parts = urlsplit(endpoint)
    head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = b64(
        json.dumps(
            {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600,
             "sub": get_settings().vapid_subject}
        ).encode()
    )
    r, s = decode_dss_signature(key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    token = f"{head}.{claims}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={public_key()}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A push service never needs to redirect us, and following one would send our signed request to a host
    nobody approved (Phase 23 security review)."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _post(endpoint: str, body: bytes, headers: dict[str, str]) -> None:
    request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    try:
        with _opener.open(request, timeout=15):
            return
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            raise MailError("gone", permanent=True) from None
        if e.code == 429 or e.code >= 500:
            raise MailError("provider_busy") from None
        raise MailError("provider_rejected", permanent=True) from None
    except (TimeoutError, OSError):
        raise MailError("provider_connect") from None


def send(endpoint: str, p256dh: str, auth: str, payload: str) -> None:
    if not allowed_endpoint(endpoint):
        raise MailError("gone", permanent=True)
    _post(
        endpoint,
        encrypt(payload.encode()[:3000], p256dh, auth),
        {"Authorization": vapid_header(endpoint), "Content-Encoding": "aes128gcm",
         "Content-Type": "application/octet-stream", "TTL": str(TTL_SECONDS)},
    )
