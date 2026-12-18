"""Phone numbers and the privacy-preserving form of any destination."""

from __future__ import annotations

import hashlib
import hmac
import re

from app.config import get_settings

_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
PHONE_CHANNELS = ("sms", "whatsapp")


def normalize_phone(raw: str | None) -> str | None:
    """`+<country><number>`, or None. A bare 10-digit number gets the default country code."""
    text = re.sub(r"[\s().\-]", "", raw or "")
    if not text or len(text) > 20:
        return None
    country = get_settings().messaging_default_country
    if text.startswith("00"):
        text = "+" + text[2:]
    elif not text.startswith("+"):
        if len(text) == 10 and text.isdigit():
            text = f"+{country}{text}"
        elif len(text) == 11 and text.startswith("0"):
            text = f"+{country}{text[1:]}"
        else:
            text = "+" + text
    return text if _E164.match(text) else None


def mask(channel: str, address: str) -> str:
    """Enough to recognise, not enough to use."""
    if channel == "email":
        name, _, domain = address.partition("@")
        return f"{name[:1]}***@{domain}"
    if channel in PHONE_CHANNELS:
        return f"{address[:3]}******{address[-3:]}"
    return "a browser"


def digest(channel: str, address: str) -> str:
    family = "phone" if channel in PHONE_CHANNELS else channel
    message = f"{family}|{address.lower()}".encode()
    return hmac.new(get_settings().secret_key.encode(), message, hashlib.sha256).hexdigest()
