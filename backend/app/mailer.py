"""Outgoing e-mail over any standard SMTP server (Phase 14).

* Nothing here is called from a request: requests only enqueue (`app.outbox`); the worker sends.
* No SMTP host configured = "not configured": nothing is sent and every screen says so. There is no
  fake "sent" state anywhere.
* The password is read only inside `send` and never logged, returned or put in an exception.
* Headers cannot be injected: every header value is stripped of control characters, addresses are
  validated, and the body is never used in a header.
* No tracking pixels, no rewritten links, no remote images. The HTML part is derived from the plain
  text (escaped, URLs made clickable).
"""

from __future__ import annotations

import html
import ipaddress
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from email_validator import EmailNotValidError, validate_email

from app.config import get_settings

log = logging.getLogger("afm.mailer")

MAX_SUBJECT_CHARS = 150
MAX_BODY_CHARS = 8000
_CONTROL = re.compile(r"[\x00-\x1f\x7f  ]")
_URL = re.compile(r"(https?://[^\s<>\"']+)")
_LOCAL_NAMES = ("localhost", "mailpit", "mailhog", "host.docker.internal")


class MailError(Exception):
    """A delivery failure reduced to a code. The server's own text is deliberately NOT kept."""

    def __init__(self, code: str, *, permanent: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.permanent = permanent


def problem() -> str | None:
    """Why mail cannot be sent right now (None = it can). Safe to show to an owner/admin."""
    s = get_settings()
    if s.mail_provider == "brevo":
        if not s.brevo_api_key:
            return "The Brevo API key is missing (AFM_BREVO_API_KEY)."
    elif not s.smtp_host.strip():
        return "No SMTP server is set (AFM_SMTP_HOST)."
    if valid_address(s.mail_from_address) is None:
        return "The sender address is missing or invalid (AFM_MAIL_FROM_ADDRESS)."
    if s.mail_provider == "smtp" and s.smtp_security == "none" and not _is_local(s.smtp_host):
        return "Unencrypted SMTP is only accepted for a server on this machine or network."
    return None


def configured() -> bool:
    return problem() is None


def _is_local(host: str) -> bool:
    host = host.strip().lower()
    if host in _LOCAL_NAMES:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def clean_header(value: str, limit: int = 200) -> str:
    """A header value on one line: control characters (CR/LF included) become spaces."""
    return _CONTROL.sub(" ", value or "").strip()[:limit]


def valid_address(value: str | None) -> str | None:
    """The normalised address, or None. Only the address itself: no display name, no list."""
    value = (value or "").strip()
    if not value or _CONTROL.search(value) or len(value) > 254 or "<" in value or "," in value:
        return None
    try:
        return validate_email(value, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def absolute_url(path: str) -> str:
    """A link into the portal. `path` starts with '/'."""
    return get_settings().public_url.rstrip("/") + path


def render_html(text: str) -> str:
    """Minimal, self-contained HTML for the plain text: escaped, paragraphs, clickable URLs."""
    paragraphs = [p for p in re.split(r"\n{2,}", text.strip()) if p.strip()]
    out = []
    for p in paragraphs:
        safe = html.escape(p)
        safe = _URL.sub(lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>', safe)
        out.append(f'<p style="margin:0 0 14px">{safe.replace(chr(10), "<br>")}</p>')
    return (
        '<div style="font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;'
        'font-size:15px;line-height:1.5;color:#1f2430;max-width:560px">' + "".join(out) + "</div>"
    )


def build_message(
    *,
    to: str,
    subject: str,
    body: str,
    unsubscribe_url: str | None = None,
) -> EmailMessage:
    s = get_settings()
    sender = valid_address(s.mail_from_address)
    recipient = valid_address(to)
    if sender is None or recipient is None:
        raise MailError("invalid_address", permanent=True)
    msg = EmailMessage()
    msg["From"] = formataddr((clean_header(s.mail_from_name, 80), sender))
    msg["To"] = recipient
    msg["Subject"] = clean_header(subject, MAX_SUBJECT_CHARS) or "(no subject)"
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    msg["Auto-Submitted"] = "auto-generated"
    support = valid_address(s.support_email)
    if support:
        msg["Reply-To"] = support
    if unsubscribe_url and unsubscribe_url.startswith(("https://", "http://")):
        msg["List-Unsubscribe"] = f"<{clean_header(unsubscribe_url, 500)}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    text = body[:MAX_BODY_CHARS]
    msg.set_content(text)
    msg.add_alternative(render_html(text), subtype="html")
    return msg


def send(msg: EmailMessage) -> str | None:
    """What the worker calls (tests replace this one and never reach a real server). Returns the id the
    provider will quote in its delivery reports."""
    if get_settings().mail_provider == "brevo":
        from app.messaging import providers  # providers import this module's error type

        return providers.send_email_api(msg)
    deliver_smtp(msg)
    return str(msg["Message-ID"] or "") or None


def deliver_smtp(msg: EmailMessage) -> None:
    """Deliver one message over SMTP. Raises MailError(code); never returns the server's wording."""
    why = problem()
    if why is not None:
        raise MailError("not_configured")
    s = get_settings()
    context = ssl.create_default_context()
    try:
        if s.smtp_security == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context
            )
        else:
            client = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        with client:
            client.ehlo()
            if s.smtp_security == "starttls":
                client.starttls(context=context)
                client.ehlo()
            if s.smtp_username:
                client.login(s.smtp_username, s.smtp_password)
            client.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise MailError("smtp_auth") from None
    except smtplib.SMTPRecipientsRefused:
        raise MailError("recipient_refused", permanent=True) from None
    except smtplib.SMTPSenderRefused:
        raise MailError("sender_refused") from None
    except smtplib.SMTPResponseException as e:
        raise MailError("smtp_rejected" if e.smtp_code >= 500 else "smtp_temporary") from None
    except TimeoutError:
        raise MailError("smtp_timeout") from None
    except ssl.SSLError:
        raise MailError("smtp_tls") from None
    except (smtplib.SMTPException, OSError):
        raise MailError("smtp_connect") from None
    except Exception:  # noqa: BLE001 - never let a provider's wording or credentials into a log
        log.warning("unexpected mail failure (%s)", "details withheld")
        raise MailError("unknown") from None
