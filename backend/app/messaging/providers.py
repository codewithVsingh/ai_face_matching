"""Who carries each channel. `none` = not set up (said plainly, nothing pretends to send), `brevo` =
the real service, `fake` = kept in memory, only in development and tests.

Brevo endpoints used (their documentation, read 2026-12-18): POST /v3/smtp/email,
/v3/transactionalSMS/send, /v3/whatsapp/sendMessage, header `api-key`. Not yet tried against the real
service: that happens when the keys are supplied. Only a failure CODE ever leaves this module."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
import uuid
from email.message import EmailMessage
from email.utils import parseaddr

from app.config import get_settings
from app.mailer import MailError

log = logging.getLogger("afm.messaging")

FAKE_SENT: list[dict] = []  # what the `fake` provider "sent" (tests)
PURPOSES = ("otp", "phone", "proofing_invite", "proofing_reminder", "document", "billing", "invitation_invite", "invitation_reminder")
LABELS = {"sms": "SMS", "whatsapp": "WhatsApp"}


def _provider(channel: str) -> str:
    s = get_settings()
    return {"sms": s.sms_provider, "whatsapp": s.whatsapp_provider}[channel]


def problem(channel: str, purpose: str | None = None) -> str | None:
    """Why this channel cannot be used right now (None = it can). Safe to show."""
    s = get_settings()
    label = LABELS[channel]
    provider = _provider(channel)
    if provider == "fake":
        return None if s.env in ("dev", "test") else f"{label} is not set up on this server."
    if provider != "brevo":
        return f"{label} is not set up on this server."
    if not s.brevo_api_key:
        return "The Brevo API key is missing (AFM_BREVO_API_KEY)."
    if channel == "sms" and not s.sms_sender:
        return "The SMS sender name is missing (AFM_SMS_SENDER)."
    if channel == "whatsapp":
        if not s.whatsapp_sender:
            return "The WhatsApp sender number is missing (AFM_WHATSAPP_SENDER)."
        if purpose and purpose not in s.whatsapp_templates:
            return "No approved WhatsApp template is set for this kind of message."
        if not purpose and not s.whatsapp_templates:
            return "No approved WhatsApp template is set (AFM_WHATSAPP_TEMPLATES)."
    return None


def configured(channel: str, purpose: str | None = None) -> bool:
    return problem(channel, purpose) is None


def brevo_post(path: str, payload: dict) -> dict:
    s = get_settings()
    request = urllib.request.Request(
        s.brevo_api_url.rstrip("/") + path,
        data=json.dumps(payload).encode(),
        headers={"api-key": s.brevo_api_key, "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=s.smtp_timeout_seconds) as response:
            body = response.read(65536)
    except urllib.error.HTTPError as e:
        try:
            code = str(json.loads(e.read(65536)).get("code") or "")
        except (ValueError, AttributeError, OSError):
            code = ""
        if e.code in (401, 403):
            raise MailError("provider_auth") from None
        if code in ("not_enough_credits", "Insufficient credits"):
            raise MailError("no_credits") from None
        if e.code == 429 or e.code >= 500:
            raise MailError("provider_busy") from None
        raise MailError("provider_rejected", permanent=True) from None
    except (TimeoutError, OSError):
        raise MailError("provider_connect") from None
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _fake(channel: str, **fields) -> str:
    message_id = f"fake-{uuid.uuid4().hex}"
    FAKE_SENT.append({"channel": channel, "id": message_id, **fields})
    return message_id


def send_sms(to: str, text: str) -> str:
    why = problem("sms")
    if why:
        raise MailError("not_configured")
    if _provider("sms") == "fake":
        return _fake("sms", to=to, text=text)
    data = brevo_post(
        "/v3/transactionalSMS/send",
        {"sender": get_settings().sms_sender, "recipient": to.lstrip("+"), "content": text,
         "type": "transactional", "unicodeEnabled": not text.isascii()},
    )
    return str(data.get("messageId") or "")


def send_whatsapp(to: str, purpose: str, params: dict) -> str:
    why = problem("whatsapp", purpose)
    if why:
        raise MailError("not_configured", permanent=True)
    if _provider("whatsapp") == "fake":
        return _fake("whatsapp", to=to, purpose=purpose, params=params)
    s = get_settings()
    data = brevo_post(
        "/v3/whatsapp/sendMessage",
        {"senderNumber": s.whatsapp_sender, "contactNumbers": [to.lstrip("+")],
         "templateId": s.whatsapp_templates[purpose], "params": params},
    )
    return str(data.get("messageId") or "")


def send_email_api(msg: EmailMessage, kind: str | None = None) -> str:
    """The same message the SMTP path would send, through Brevo's API (needs only the API key)."""
    s = get_settings()
    name, address = parseaddr(str(msg["From"]))
    plain = msg.get_body(("plain",))
    rich = msg.get_body(("html",))
    payload: dict = {
        "sender": {"email": address, **({"name": name[:70]} if name else {})},
        "to": [{"email": parseaddr(str(msg["To"]))[1]}],
        "subject": str(msg["Subject"]),
        "textContent": plain.get_content() if plain else "",
    }
    if rich:
        payload["htmlContent"] = rich.get_content()
    if msg["Reply-To"]:
        payload["replyTo"] = {"email": parseaddr(str(msg["Reply-To"]))[1]}
    extra = {h: str(msg[h]) for h in ("List-Unsubscribe", "List-Unsubscribe-Post") if msg[h]}
    if extra:
        payload["headers"] = extra
    if not s.brevo_api_key:
        raise MailError("not_configured")
    return str(brevo_post("/v3/smtp/email", payload).get("messageId") or "")
