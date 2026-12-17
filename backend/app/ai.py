"""Optional AI text assistance (Phase 9): two small tools, a hard budget, and local fallbacks.

* Tools: an event-description writer and an album-name suggester. Nothing else, and nothing here ever
  acts on its own: the caller gets text to review.
* Provider: Groq's OpenAI-compatible endpoint, free plan only. There is no paid fallback model and no
  retry loop: one request per click, and a 429 or timeout simply means "use the template".
* Privacy: only a generic event type, an optional style/place and a few keywords the photographer typed
  are sent. Event names, client details, notes and photos are never sent, and input that looks like an
  e-mail address, phone number or web address is refused.
* Budget: every attempt is a row in `ai_usage` (counts and token totals, never text). A small shared
  application budget, a per-workspace daily budget and a per-user minute budget apply, all below the
  free allowance. Reservations are made under an advisory lock so concurrent requests cannot overshoot.
* The API key (`AFM_GROQ_API_KEY`) is read from settings only. It is never logged, returned or stored.
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypeVar

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AiUsage, AuditEvent

log = logging.getLogger("afm.ai")
T = TypeVar("T")

TOOL_DESCRIPTION = "event_description"
TOOL_ALBUMS = "album_suggestions"
_LOCK_KEY = 0x41464D5F4149  # "AFM_AI": serialises budget reservations across API processes

EVENT_TYPE_LABELS = {
    "wedding": "wedding",
    "engagement": "engagement",
    "birthday": "birthday party",
    "corporate": "corporate event",
    "conference": "conference",
    "sports": "sports event",
    "exhibition": "exhibition",
    "graduation": "graduation ceremony",
}


class AiUnavailable(Exception):
    """The tool could not use the provider. `reason` is a short code the portal turns into a message."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


REASON_TEXT = {
    "not_configured": "AI assistance is not set up on this installation, so a ready-made template is shown.",
    "budget_tokens": "The shared AI allowance for this minute or day is used up, so a ready-made template is shown.",
    "budget_app": "The shared AI allowance is used up for now, so a ready-made template is shown.",
    "budget_workspace": "This workspace has used today's AI allowance, so a ready-made template is shown.",
    "budget_user": "You are asking too quickly. A ready-made template is shown; try the AI again in a minute.",
    "cooling_down": "The AI service asked us to slow down, so a ready-made template is shown.",
    "rate_limited": "The AI service is at its limit right now, so a ready-made template is shown.",
    "timeout": "The AI service did not answer in time, so a ready-made template is shown.",
    "error": "The AI service is not available right now, so a ready-made template is shown.",
    "invalid": "The AI answer could not be used, so a ready-made template is shown.",
}


def configured() -> bool:
    return bool(get_settings().groq_api_key.strip())


# ---- input hygiene -----------------------------------------------------------------------------
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_URL = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)
_DIGITS = re.compile(r"(?:\d[\s().-]*){7,}")


class UnsafeInput(ValueError):
    pass


def clean_input(value: str | None, max_len: int, label: str) -> str:
    v = " ".join((value or "").split())
    if len(v) > max_len:
        raise UnsafeInput(f"{label} is too long (at most {max_len} characters).")
    if _EMAIL.search(v) or _URL.search(v) or _DIGITS.search(v):
        raise UnsafeInput(
            f"{label} looks like it contains contact details or a web address. "
            "Describe the event in general words only."
        )
    return v


# ---- the budget ledger -------------------------------------------------------------------------
@dataclass
class Budget:
    app_minute: int
    app_day: int
    org_day: int
    user_minute: int


def _count(db: Session, since: datetime, **where) -> int:
    q = select(func.count()).select_from(AiUsage).where(AiUsage.created_at >= since)
    for col, val in where.items():
        q = q.where(getattr(AiUsage, col) == val)
    return db.scalar(q) or 0


def usage_today(db: Session, org_id: uuid.UUID) -> int:
    since = datetime.now(UTC) - timedelta(days=1)
    return _count(db, since, org_id=org_id)


def _tokens(db: Session, since: datetime) -> int:
    """Tokens spent or reserved since `since`. A reservation counts its estimate until it is settled."""
    total = db.scalar(
        select(func.coalesce(func.sum(AiUsage.prompt_tokens + AiUsage.completion_tokens), 0)).where(
            AiUsage.created_at >= since
        )
    )
    return int(total or 0)


def estimate_prompt_tokens(messages: list[dict]) -> int:
    """A deliberately high estimate (one token per three characters) so the budget errs on the safe side."""
    return sum(len(str(m.get("content", ""))) for m in messages) // 3 + 16 * len(messages)


def _reserve(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID, tool: str, est_prompt: int = 0
) -> int:
    s = get_settings()
    est = est_prompt + s.ai_max_output_tokens  # the most this request can cost
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    now = datetime.now(UTC)
    minute, day = now - timedelta(minutes=1), now - timedelta(days=1)
    if (
        db.scalar(
            select(func.count())
            .select_from(AiUsage)
            .where(AiUsage.created_at >= minute, AiUsage.status == "rate_limited")
        )
        or 0
    ):
        db.rollback()
        raise AiUnavailable(
            "cooling_down"
        )  # the provider just said no: do not ask again for a minute
    if _count(db, minute) >= s.ai_app_per_minute or _count(db, day) >= s.ai_app_per_day:
        db.rollback()
        raise AiUnavailable("budget_app")
    if (
        _tokens(db, minute) + est > s.ai_app_tokens_per_minute
        or _tokens(db, day) + est > s.ai_app_tokens_per_day
    ):
        db.rollback()
        raise AiUnavailable("budget_tokens")
    if _count(db, day, org_id=org_id) >= s.ai_org_per_day:
        db.rollback()
        raise AiUnavailable("budget_workspace")
    if _count(db, minute, user_id=user_id) >= s.ai_user_per_minute:
        db.rollback()
        raise AiUnavailable("budget_user")
    row = AiUsage(
        org_id=org_id,
        user_id=user_id,
        tool=tool,
        model=s.ai_model,
        status="reserved",
        prompt_tokens=est_prompt,  # replaced by the provider's real numbers when the answer arrives
        completion_tokens=s.ai_max_output_tokens,
    )
    db.add(row)
    db.commit()  # releases the lock and makes the reservation visible to the next request
    return row.id


def _finish(db: Session, row_id: int, status: str, prompt: int = 0, completion: int = 0) -> None:
    row = db.get(AiUsage, row_id)
    if row is not None:
        row.status = status
        if (
            prompt or completion
        ):  # no numbers from the provider: the reservation's estimate stays counted
            row.prompt_tokens, row.completion_tokens = prompt, completion
        db.commit()


def status_for(db: Session, org_id: uuid.UUID) -> dict:
    s = get_settings()
    used = usage_today(db, org_id) if configured() else 0
    return {
        "configured": configured(),
        "model": s.ai_model if configured() else None,
        "workspace_used_today": used,
        "workspace_limit_today": s.ai_org_per_day,
        "message": None
        if configured()
        else "AI assistance is not set up on this installation. Ready-made templates are available instead.",
    }


# ---- provider ----------------------------------------------------------------------------------
def post_chat(messages: list[dict], max_tokens: int) -> tuple[str, int, int]:
    """One chat completion. Returns (text, prompt_tokens, completion_tokens). Raises AiUnavailable.
    Replaced in tests: the suite never calls the provider."""
    s = get_settings()
    if os.environ.get("PYTEST_CURRENT_TEST") and "groq.com" in s.ai_base_url:
        # a second lock behind the test fixture: a test process can never reach the real provider
        raise AiUnavailable("error")
    body = {
        "model": s.ai_model,
        "messages": messages,
        "temperature": 0.6,
        "max_completion_tokens": max_tokens,
        "reasoning_effort": "low",
        "response_format": {"type": "json_object"},
    }
    try:
        with httpx.Client(timeout=s.ai_timeout_seconds) as client:
            r = client.post(
                f"{s.ai_base_url.rstrip('/')}/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {s.groq_api_key.strip()}"},
            )
    except httpx.TimeoutException:
        raise AiUnavailable("timeout") from None
    except httpx.HTTPError:
        raise AiUnavailable("error") from None
    if r.status_code == 429:
        raise AiUnavailable("rate_limited")
    if r.status_code >= 400:
        log.warning(
            "AI provider answered HTTP %s", r.status_code
        )  # status only: never the body or headers
        raise AiUnavailable("error")
    try:
        data = r.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        return (
            content,
            int(usage.get("prompt_tokens") or 0),
            int(usage.get("completion_tokens") or 0),
        )
    except (ValueError, KeyError, IndexError, TypeError):
        raise AiUnavailable("invalid") from None


_post = post_chat  # the name _ask calls; tests replace it so no test ever reaches the provider


def _ask(
    db: Session,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    tool: str,
    messages: list[dict],
    check: Callable[[dict], T],
) -> T:
    """One request. `check` turns the parsed JSON into the final value or raises AiUnavailable."""
    if not configured():
        raise AiUnavailable("not_configured")
    row_id = _reserve(db, org_id, user_id, tool, estimate_prompt_tokens(messages))
    try:
        content, p, c = _post(messages, get_settings().ai_max_output_tokens)
    except AiUnavailable as exc:
        _finish(
            db,
            row_id,
            exc.reason if exc.reason in ("rate_limited", "timeout", "invalid") else "error",
        )
        raise
    except Exception:  # never let an adapter bug break the page: fall back to the template
        log.exception("unexpected error in the AI adapter")
        _finish(db, row_id, "error")
        raise AiUnavailable("error") from None
    try:
        data = json.loads(content)
        if not isinstance(data, dict):
            raise TypeError
    except (ValueError, TypeError):
        _finish(db, row_id, "invalid", p, c)
        raise AiUnavailable("invalid") from None
    try:
        result = check(data)
    except AiUnavailable:
        _finish(db, row_id, "invalid", p, c)
        raise
    _finish(db, row_id, "ok", p, c)
    return result


# ---- tool 1: event description ------------------------------------------------------------------
MAX_DESCRIPTION = 600
EVENT_DESC_DAILY_LIMIT = 3
_TONES = {
    "warm": "warm and friendly",
    "professional": "polished and professional",
    "playful": "light and playful",
}


def event_description_used_today(db: Session, event_id: uuid.UUID) -> int:
    """Count description generation/refine uses for a single event over the last 24 hours."""
    since = datetime.now(UTC) - timedelta(days=1)
    return (
        db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.event_id == event_id,
                AuditEvent.action == "ai.event_description",
                AuditEvent.created_at >= since,
            )
        )
        or 0
    )


def _type_label(event_type: str) -> str:
    return EVENT_TYPE_LABELS.get(event_type, event_type or "event")


def _polish_notes(raw: str) -> str:
    cleaned = re.sub(r"\s*[;\n]+\s*", ", ", raw.strip())
    cleaned = " ".join(cleaned.split()).strip(" ,.")
    if not cleaned:
        return ""
    return cleaned[0].upper() + cleaned[1:]


def template_description(
    event_type: str,
    place: str = "",
    tone: str = "warm",
    *,
    draft_text: str = "",
    mode: str = "generate",
) -> str:
    kind = _type_label(event_type)
    where = f" in {place}" if place else ""
    polished = _polish_notes(draft_text)
    if polished:
        has_where = place and place.lower() in polished.lower()
        intro_where = "" if has_where else where
        if mode == "refine" or len(polished) >= 80:
            body = polished if polished.endswith((".", "!", "?")) else f"{polished}."
            if tone == "professional":
                return (
                    f"{body} Curated from the {kind}{intro_where} so guests can browse albums "
                    "and download their favourite moments."
                )[:MAX_DESCRIPTION]
            if tone == "playful":
                return (
                    f"{body} Explore the gallery from this {kind}{intro_where}, spot your favourite "
                    "smiles and share the highlights!"
                )[:MAX_DESCRIPTION]
            return (
                f"{body} Relive the best moments from this {kind}{intro_where}—browse the albums "
                "and keep your favourite photographs."
            )[:MAX_DESCRIPTION]
        lead = polished[0].lower() + polished[1:] if len(polished) > 1 else polished.lower()
        if tone == "professional":
            return (
                f"A curated collection from the {kind}{intro_where}, capturing {lead}. "
                "Browse the albums to revisit and save your favourite photographs."
            )[:MAX_DESCRIPTION]
        if tone == "playful":
            return (
                f"Highlights from the {kind}{intro_where} featuring {lead}! "
                "Dive into the albums to find your favourite moments and share the memories."
            )[:MAX_DESCRIPTION]
        return (
            f"Relive the {kind}{intro_where}, featuring {lead}. "
            "Browse the albums to find your favourite moments and keep them to share."
        )[:MAX_DESCRIPTION]
    if tone == "professional":
        return (
            f"A complete photographic record of the {kind}{where}, organised into albums so every "
            "guest can find and keep the moments that matter to them."
        )
    if tone == "playful":
        return (
            f"All the smiles, surprises and spontaneous moments from the {kind}{where}, "
            "collected in one place for everyone to enjoy and share."
        )
    return (
        f"Relive the {kind}{where} through the photographs. Browse the albums, find your favourite "
        "moments and keep them to share with the people who were there."
    )


def clean_description(value: object) -> str:
    if not isinstance(value, str):
        raise AiUnavailable("invalid")
    v = " ".join(value.split()).strip()
    if not 20 <= len(v) <= MAX_DESCRIPTION * 2 or _EMAIL.search(v) or _URL.search(v):
        raise AiUnavailable("invalid")
    return v[:MAX_DESCRIPTION].rstrip()


def describe_event(
    db: Session,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    event_type: str,
    *,
    place: str = "",
    tone: str = "warm",
    keywords: str = "",
    style: str = "",
    draft_text: str = "",
    mode: str = "generate",
) -> tuple[str, str, str | None]:
    """-> (text, source, reason). source is "ai" or "template"; reason is why a template was used."""
    tone = tone if tone in _TONES else "warm"
    info = [f"Event type: {_type_label(event_type)}"]
    if style:
        info.append(f"Style or tradition: {style}")
    if place:
        info.append(f"Place (city or region): {place}")
    if keywords:
        info.append(f"Things to mention: {keywords}")
    if draft_text:
        info.append(f"Short notes or draft to refine: {draft_text}")
    action_instruction = (
        "Refine and rewrite the photographer's rough notes or draft into two or three polished, "
        "engaging sentences for an online photo gallery."
        if draft_text or mode == "refine"
        else "You write short event descriptions for a photographer's online gallery."
    )
    messages = [
        {
            "role": "system",
            "content": (
                f"{action_instruction} "
                'Reply with JSON only: {"description": "..."}. Write two or three sentences, at most '
                f"{MAX_DESCRIPTION - 100} characters, in a {_TONES[tone]} tone. Use only the facts given. "
                "Do not invent names, dates, venues or numbers, and do not mention contact details."
            ),
        },
        {"role": "user", "content": "\n".join(info)},
    ]
    try:
        text_ = _ask(
            db,
            org_id,
            user_id,
            TOOL_DESCRIPTION,
            messages,
            lambda d: clean_description(d.get("description")),
        )
        return text_, "ai", None
    except AiUnavailable as exc:
        return (
            template_description(
                event_type, place, tone, draft_text=draft_text, mode=mode
            ),
            "template",
            exc.reason,
        )


# ---- tool 2: album suggestions ------------------------------------------------------------------
_ALBUM_TEMPLATES: dict[str, list[str]] = {
    "wedding": [
        "Getting Ready",
        "Ceremony",
        "Family Portraits",
        "Couple Portraits",
        "Reception",
        "Highlights",
    ],
    "wedding:indian": [
        "Haldi",
        "Mehendi",
        "Sangeet",
        "Wedding Ceremony",
        "Reception",
        "Highlights",
    ],
    "engagement": [
        "The Proposal",
        "Couple Portraits",
        "Family and Friends",
        "Celebration",
        "Highlights",
    ],
    "birthday": [
        "Arrivals",
        "Decorations",
        "Cake Cutting",
        "Games and Fun",
        "Family and Friends",
        "Highlights",
    ],
    "corporate": ["Arrivals", "Keynotes", "Networking", "Team Moments", "Awards", "Highlights"],
    "conference": [
        "Registration",
        "Keynotes",
        "Sessions and Panels",
        "Networking",
        "Sponsors and Exhibits",
        "Highlights",
    ],
    "sports": ["Warm-up", "Action", "Team Moments", "Awards", "Spectators", "Highlights"],
    "exhibition": ["Setup", "Opening", "Exhibits", "Visitors", "Talks", "Highlights"],
    "graduation": [
        "Arrivals",
        "Ceremony",
        "Graduates",
        "Family and Friends",
        "Celebration",
        "Highlights",
    ],
}
_GENERIC_ALBUMS = ["Arrivals", "Main Event", "Group Photos", "Candid Moments", "Highlights"]
_ALBUM_NAME = re.compile(r"^[\w][\w &',./()+\-]{0,59}$", re.UNICODE)


def template_albums(event_type: str, style: str = "") -> list[str]:
    key = event_type if event_type in _ALBUM_TEMPLATES else ""
    if key == "wedding" and "indian" in style.lower():
        key = "wedding:indian"
    return list(_ALBUM_TEMPLATES.get(key, _GENERIC_ALBUMS))


def clean_albums(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AiUnavailable("invalid")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        name = " ".join(item.split()).strip(" .")
        if not name or not _ALBUM_NAME.match(name) or _EMAIL.search(name) or _URL.search(name):
            continue
        if name.lower() not in {n.lower() for n in out}:
            out.append(name)
    if len(out) < 3:
        raise AiUnavailable("invalid")
    return out[:10]


def suggest_albums(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID, event_type: str, *, style: str = ""
) -> tuple[list[str], str, str | None]:
    info = [f"Event type: {_type_label(event_type)}"]
    if style:
        info.append(f"Style or tradition: {style}")
    messages = [
        {
            "role": "system",
            "content": (
                "You suggest album names for organising event photographs. Reply with JSON only: "
                '{"albums": ["...", "..."]}. Give 5 to 8 short names (at most 4 words each) in the order '
                "the event usually unfolds, ending with a Highlights album. No numbering, no descriptions."
            ),
        },
        {"role": "user", "content": "\n".join(info)},
    ]
    try:
        names = _ask(
            db, org_id, user_id, TOOL_ALBUMS, messages, lambda d: clean_albums(d.get("albums"))
        )
        return names, "ai", None
    except AiUnavailable as exc:
        return template_albums(event_type, style), "template", exc.reason
