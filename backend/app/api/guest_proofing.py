"""Phase 16: the client's side of proofing (guest cookie session, never the photographer API).

The client is found from the session's own link, never from anything the request says, so one client
can neither read nor change another's selection. Every photo goes through `load_visible_asset`: a photo
the link cannot see answers 404 exactly like a photo that does not exist. A photographer's preview
session can look but never marks anything."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import select

from app import gallery_access
from app import proofing as rules
from app.deps import DbSession
from app.guest_deps import Guest, GuestContext, load_visible_asset, visible_asset_filter
from app.models import (
    MAX_PROOF_NOTE,
    MediaAsset,
    ProofClient,
    Proofing,
    ProofSelection,
)
from app.ratelimit import enforce

router = APIRouter(prefix="/api/guest/proofing", tags=["guest"])

Note = Annotated[str, StringConstraints(max_length=MAX_PROOF_NOTE * 2)]  # trimmed to the limit below
FinalNote = Annotated[str, StringConstraints(max_length=rules.MAX_CLIENT_NOTE * 2)]
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _plain(text: str, limit: int) -> str | None:
    """Plain text: no control characters, runs of blank lines tightened, at most `limit` characters."""
    s = _CONTROL.sub("", text.replace("\t", " ")).strip()
    s = re.sub(r"\n{3,}", "\n\n", s)
    if len(s) > limit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Keep it to {limit} characters or fewer"
        )
    return s or None


class MarkIn(BaseModel):
    """What changed for one photo. Only the fields that are sent change; `choice: null` clears it."""

    model_config = ConfigDict(extra="forbid")
    choice: Literal["selected", "maybe", "rejected"] | None = None
    favorite: bool | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _something(self):
        if not self.model_fields_set:
            raise ValueError("Send a choice, a favourite or a note")
        if "favorite" in self.model_fields_set and self.favorite is None:
            raise ValueError("favorite must be true or false")
        return self


class SubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: FinalNote | None = None


class CountsOut(BaseModel):
    selected: int = 0
    maybe: int = 0
    rejected: int = 0
    favorites: int = 0
    noted: int = 0


class ProgressOut(BaseModel):
    counts: CountsOut
    needed: int | None  # more photos to select before submitting (None = no minimum)
    percent: int | None
    can_submit: bool
    lock_reason: str | None  # submitted | approved | deadline_passed | None


class StateOut(ProgressOut):
    id: uuid.UUID
    title: str
    instructions: str | None
    client_name: str
    state: str  # open | submitted | approved
    round: int
    min_select: int | None
    max_select: int | None
    deadline_at: datetime | None
    total_photos: int
    reopen_note: str | None
    submitted_at: datetime | None
    approved_at: datetime | None
    can_download: bool


class MarkOut(BaseModel):
    asset_id: uuid.UUID
    choice: str | None
    favorite: bool
    note: str | None


class MarkResult(BaseModel):
    mark: MarkOut | None  # None = nothing is marked on that photo any more
    progress: ProgressOut


def _no_preview(ctx: GuestContext) -> None:
    if ctx.grant.preview:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This is a preview: it cannot change a selection."
        )


def _mine(db, ctx: GuestContext) -> tuple[Proofing, ProofClient]:
    row = rules.client_for_grant(db, ctx.grant)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not for a proofing")
    return row


def _names(db, c: ProofClient) -> str:
    """"Asha", or "Asha & Ravi" when a second person shares the selection."""
    more = db.scalars(select(ProofClient.name).where(ProofClient.joint_with == c.id).order_by(ProofClient.created_at))
    return " & ".join([c.name, *more])


def _progress(db, p: Proofing, c: ProofClient) -> ProgressOut:
    k = rules.counts_for(db, p, [c.id]).get(c.id, rules.Counts())
    reason = rules.lock_reason(p, c)
    ok = (
        reason is None
        and k.selected >= 1
        and (not p.min_select or k.selected >= p.min_select)
        and (not p.max_select or k.selected <= p.max_select)
    )
    return ProgressOut(
        counts=CountsOut(
            selected=k.selected,
            maybe=k.maybe,
            rejected=k.rejected,
            favorites=k.favorites,
            noted=k.noted,
        ),
        needed=rules.needed(p, k.selected),
        percent=rules.percent(p, k.selected),
        can_submit=ok,
        lock_reason=reason,
    )


def _mark(m: ProofSelection | None) -> MarkOut | None:
    return (
        MarkOut(asset_id=m.asset_id, choice=m.choice, favorite=m.favorite, note=m.note)
        if m is not None
        else None
    )


@router.get("", response_model=StateOut)
def my_proofing(ctx: Guest, db: DbSession) -> StateOut:
    p, c = _mine(db, ctx)
    if c.opened_at is None and not ctx.grant.preview:
        c.opened_at = datetime.now(UTC)
        db.commit()
    prog = _progress(db, p, c)
    return StateOut(
        **prog.model_dump(),
        id=p.id,
        title=p.title,
        instructions=p.instructions,
        client_name=_names(db, c),
        state=c.state,
        round=c.round,
        min_select=p.min_select,
        max_select=p.max_select,
        deadline_at=p.deadline_at,
        total_photos=rules.total_photos(db, p),
        reopen_note=c.reopen_note if c.round > 1 else None,
        submitted_at=c.submitted_at,
        approved_at=c.approved_at,
        can_download=gallery_access.can_download(ctx.grant, ctx.event),
    )


@router.get("/marks", response_model=list[MarkOut])
def my_marks(ctx: Guest, db: DbSession) -> list[MarkOut]:
    """Every photo this client marked, limited to the photos their link can still show."""
    _, c = _mine(db, ctx)
    rows = db.scalars(
        select(ProofSelection)
        .join(MediaAsset, MediaAsset.id == ProofSelection.asset_id)
        .where(ProofSelection.client_id == c.id, *visible_asset_filter(ctx))
        .order_by(ProofSelection.updated_at)
    )
    return [_mark(m) for m in rows]  # type: ignore[misc]


@router.put("/marks/{asset_id}", response_model=MarkResult)
def mark_photo(asset_id: uuid.UUID, body: MarkIn, ctx: Guest, db: DbSession) -> MarkResult:
    _no_preview(ctx)
    p, c = _mine(db, ctx)
    enforce(db, "guest.proof", f"session:{ctx.session.id}")
    asset = load_visible_asset(db, ctx, asset_id)  # a photo this link cannot see: 404
    fields: dict = {}
    sent = body.model_fields_set
    if "choice" in sent:
        fields["choice"] = body.choice
    if "favorite" in sent:
        fields["favorite"] = bool(body.favorite)
    if "note" in sent:
        fields["note"] = _plain(body.note or "", MAX_PROOF_NOTE)
    row = rules.apply_mark(db, p, c, asset, fields)
    db.commit()
    return MarkResult(mark=_mark(row), progress=_progress(db, p, c))


@router.post("/submit", response_model=StateOut)
def submit_selection(body: SubmitIn, ctx: Guest, db: DbSession) -> StateOut:
    _no_preview(ctx)
    p, c = _mine(db, ctx)
    enforce(db, "guest.proof", f"session:{ctx.session.id}")
    note = _plain(body.note or "", rules.MAX_CLIENT_NOTE)
    rules.submit(db, p, c, ctx.event, note)
    db.commit()
    return my_proofing(ctx, db)
