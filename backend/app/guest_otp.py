"""Stateless HMAC-signed 6-digit one-time codes, by e-mail address only.

Sending is NOT built yet. Until it is, a code exists only in test mode, where it is handed back to the
caller and shown on screen, so it proves nothing about who they are. Outside test mode no code is
issued and the option cannot be switched on (see `available`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from typing import Literal

from app.config import get_settings

OTP_TTL_SECONDS = 600
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def available() -> bool:
    """Can a code reach the person asking? Only on a developer machine, until e-mail sending is built."""
    return get_settings().env == "dev"


UNAVAILABLE = "E-mail codes cannot be sent yet, so this option is not available on this server."


def normalize_email(raw: str) -> str:
    """Validate and normalize an e-mail address."""
    email = "".join((raw or "").split()).lower()
    if not email:
        raise ValueError("Enter your e-mail address.")
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise ValueError("Enter a valid e-mail address.")
    return email


def _key() -> bytes:
    return get_settings().secret_key.encode("utf-8")


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _b64d(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _code_digest(scope: str, code: str) -> str:
    msg = f"{scope}:{code}".encode()
    return hmac.new(_key(), msg, hashlib.sha256).hexdigest()


def _sign_payload(scope: str, fields: dict[str, object], code: str) -> str:
    exp = int(time.time()) + OTP_TTL_SECONDS
    payload = json.dumps(
        {**fields, "h": _code_digest(scope, code), "exp": exp},
        separators=(",", ":"),
    ).encode("utf-8")
    sig = hmac.new(_key(), payload, hashlib.sha256).digest()
    return f"{_b64e(payload)}.{_b64e(sig)}"


def _verify_payload(
    scope: str, expected_fields: dict[str, object], code: str, challenge_token: str
) -> bool:
    clean_code = (code or "").strip()
    if not clean_code or not challenge_token or "." not in challenge_token:
        return False
    try:
        p_b64, s_b64 = challenge_token.split(".", 1)
        payload_bytes = _b64d(p_b64)
        sig = _b64d(s_b64)
    except (ValueError, TypeError):
        return False
    expected_sig = hmac.new(_key(), payload_bytes, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected_sig):
        return False
    try:
        data = json.loads(payload_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    if any(data.get(k) != v for k, v in expected_fields.items()):
        return False
    exp = data.get("exp")
    if not isinstance(exp, int) or int(time.time()) > exp:
        return False
    expected_digest = _code_digest(scope, clean_code)
    stored_digest = str(data.get("h") or "")
    return hmac.compare_digest(stored_digest, expected_digest)


def issue_challenge(grant_id: uuid.UUID, raw_email: str) -> tuple[str, str, str]:
    """Return `(email, code, signed_challenge_token)`."""
    email = normalize_email(raw_email)
    code = f"{secrets.randbelow(900000) + 100000}"
    token = _sign_payload(f"guest:{grant_id}:{email}", {"g": str(grant_id), "c": email}, code)
    return email, code, token


def verify_challenge(grant_id: uuid.UUID, raw_email: str, code: str, challenge_token: str) -> bool:
    try:
        email = normalize_email(raw_email)
    except ValueError:
        return False
    return _verify_payload(
        f"guest:{grant_id}:{email}", {"g": str(grant_id), "c": email}, code, challenge_token
    )


def issue_staff_challenge(
    user_id: uuid.UUID, grant_id: uuid.UUID, action: Literal["revoke", "replace"], email: str
) -> tuple[str, str]:
    """Issue a 6-digit OTP challenge bound to one staff user, grant, and critical action."""
    code = f"{secrets.randbelow(900000) + 100000}"
    scope = f"staff:{user_id}:{grant_id}:{action}"
    token = _sign_payload(
        scope,
        {"u": str(user_id), "g": str(grant_id), "a": action, "e": email.lower()},
        code,
    )
    return code, token


def verify_staff_challenge(
    user_id: uuid.UUID,
    grant_id: uuid.UUID,
    action: Literal["revoke", "replace"],
    email: str,
    code: str,
    challenge_token: str,
) -> bool:
    """Verify a critical-action OTP issued for `(user_id, grant_id, action)`."""
    scope = f"staff:{user_id}:{grant_id}:{action}"
    return _verify_payload(
        scope,
        {"u": str(user_id), "g": str(grant_id), "a": action, "e": email.lower()},
        code,
        challenge_token,
    )
