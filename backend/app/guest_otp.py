"""HMAC-signed 6-digit one-time codes, to an e-mail address or a mobile number.

The code is sent by e-mail, SMS or WhatsApp when that channel is set up (22.3). On a developer machine
with nothing set up it is handed back and shown on screen instead, which proves nothing about who the
person is; outside development, no channel means no codes. A code works once and allows five tries."""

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

from sqlalchemy.orm import Session

from app import mailer, mailtext, outbox, ratelimit
from app.config import get_settings
from app.messaging import addresses, providers

OTP_TTL_SECONDS = 600
MAX_TRIES = 5
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def phone_channel() -> str | None:
    """How a code reaches a mobile number here, if at all."""
    if providers.configured("sms"):
        return "sms"
    return "whatsapp" if providers.configured("whatsapp", "otp") else None


def shows_on_screen() -> bool:
    return get_settings().env == "dev"


def available() -> bool:
    """Can a code reach the person asking?"""
    return mailer.configured() or phone_channel() is not None or shows_on_screen()


UNAVAILABLE = "Codes cannot be sent from this server yet, so this option is not available."


def normalize_contact(raw: str) -> tuple[str, str]:
    """`("email", address)` or `("phone", "+91…")`."""
    if "@" in (raw or ""):
        return "email", normalize_email(raw)
    phone = addresses.normalize_phone(raw)
    if phone is None:
        raise ValueError("Enter your e-mail address or mobile number.")
    return "phone", phone


def deliver(
    db: Session, contact: str, code: str, *, who: str, org_id=None, event_id=None, metered: bool = True
) -> str | None:
    """Queue the code. Returns the channel used, or None when it must be shown on screen instead.
    Raises ValueError with a plain message when it can be neither sent nor shown. The caller commits."""
    kind, value = normalize_contact(contact)
    minutes = OTP_TTL_SECONDS // 60
    if kind == "email":
        if not mailer.configured():
            if shows_on_screen():
                return None
            raise ValueError("Codes cannot be sent by e-mail from this server.")
        subject, body = mailtext.one_time_code(who, code, minutes)
        result = outbox.enqueue(
            db, kind="account.code" if org_id is None else "guest.code", to_email=value,
            subject=subject, body=body, org_id=org_id, event_id=event_id,
        )
        channel = "email"
    else:
        channel = phone_channel()
        if channel is None:
            if shows_on_screen():
                return None
            raise ValueError("Codes cannot be sent to a mobile number from this server.")
        result = outbox.enqueue(
            db, kind="account.code" if org_id is None else "guest.code", channel=channel, to_phone=value,
            body=mailtext.one_time_code_short(who, code, minutes), purpose="otp", params={"code": code},
            org_id=org_id, event_id=event_id, metered=metered, urgent=True,
        )
    if result != "queued":
        raise ValueError(
            "A code cannot be sent right now. Ask your photographer."
            if result == "over_allowance" else "A code cannot be sent to that address."
        )
    return channel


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
    """Return `(contact, code, signed_challenge_token)`."""
    email = normalize_contact(raw_email)[1]
    code = f"{secrets.randbelow(900000) + 100000}"
    token = _sign_payload(f"guest:{grant_id}:{email}", {"g": str(grant_id), "c": email}, code)
    return email, code, token


def verify_challenge(grant_id: uuid.UUID, raw_email: str, code: str, challenge_token: str) -> bool:
    try:
        email = normalize_contact(raw_email)[1]
    except ValueError:
        return False
    return _verify_payload(
        f"guest:{grant_id}:{email}", {"g": str(grant_id), "c": email}, code, challenge_token
    )


def use(db: Session, challenge_token: str, check) -> bool:
    """Run `check()` for one challenge, allowing at most MAX_TRIES tries and one success."""
    if ratelimit.hit(db, "otp.try", challenge_token, OTP_TTL_SECONDS * 2) > MAX_TRIES:
        return False
    if not check():
        return False
    return ratelimit.hit(db, "otp.used", challenge_token, OTP_TTL_SECONDS * 2) <= 1


def issue_phone_challenge(user_id: uuid.UUID, phone: str) -> tuple[str, str]:
    code = f"{secrets.randbelow(900000) + 100000}"
    return code, _sign_payload(f"phone:{user_id}:{phone}", {"u": str(user_id), "p": phone}, code)


def verify_phone_challenge(user_id: uuid.UUID, phone: str, code: str, challenge_token: str) -> bool:
    return _verify_payload(
        f"phone:{user_id}:{phone}", {"u": str(user_id), "p": phone}, code, challenge_token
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
