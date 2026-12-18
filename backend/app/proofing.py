"""Phase 16 proofing: the rules shared by the studio endpoints and the client endpoints.

A *proofing* is a selection round over the photos of one event (or one album / collection of it).
Each invited *client* has their own link and their own selection. The client, not the link, owns the
selection (replacing a lost link repoints `ProofClient.grant_id`), and every mark is keyed by the
photo's id, never by its file name.

Who may do what is decided here, in one place, inside the transaction that writes:

* a client edits only while `open` and before the deadline (`lock_reason`);
* the maximum is checked while the client's row is locked, so two open tabs cannot exceed it;
* the minimum, the maximum and "at least one photo" are checked on submit, over the photos the link
  can still see (a photo hidden or trashed afterwards does not count);
* a submission is frozen as a snapshot, so a later change to a file is visible, never silent.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app import notifications, removals
from app.audit import audit
from app.guest_deps import visible_filter
from app.models import (
    AccessGrant,
    Event,
    MediaAsset,
    ProofClient,
    Proofing,
    ProofSelection,
    ProofSubmission,
)

MAX_PROOFINGS_PER_EVENT = 20
MAX_CLIENTS_PER_PROOFING = 20
MAX_SHARING_PER_SELECTION = 3  # a couple or a small family, not a crowd
MAX_MARKS_PER_CLIENT = 5000  # photos one client may mark in any way
MAX_INSTRUCTIONS = 1000
MAX_CLIENT_NOTE = 1000
MAX_REOPEN_NOTE = 300

_LOCKED = {
    "submitted": "You have submitted your selection. The studio can reopen it if you need changes.",
    "approved": "Your selection has been approved by the studio.",
    "deadline_passed": "The selection deadline has passed. Ask the studio if you need more time.",
}


def refuse(code: str, message: str, http: int = status.HTTP_409_CONFLICT, **more) -> HTTPException:
    """A refusal the portal can explain: a stable `code` plus a plain sentence."""
    return HTTPException(http, {"code": code, "message": message, **more})


def scope_clauses(p: Proofing) -> list[ColumnElement[bool]]:
    """The photos this proofing's clients may see and choose from: exactly what a link scoped to the
    proofing's album / collection (or the whole event) shows, private-collection rule included."""
    return visible_filter(p.event_id, p.album_id, p.collection_id)


@dataclass(frozen=True)
class Counts:
    selected: int = 0
    maybe: int = 0
    rejected: int = 0
    favorites: int = 0
    noted: int = 0


def counts_for(db: Session, p: Proofing, client_ids: list[uuid.UUID]) -> dict[uuid.UUID, Counts]:
    """Marks per client, over the photos still visible to the proofing's links."""
    if not client_ids:
        return {}
    sel = ProofSelection
    rows = db.execute(
        select(
            sel.client_id,
            func.count().filter(sel.choice == "selected"),
            func.count().filter(sel.choice == "maybe"),
            func.count().filter(sel.choice == "rejected"),
            func.count().filter(sel.favorite.is_(True)),
            func.count().filter(sel.note.is_not(None)),
        )
        .join(MediaAsset, MediaAsset.id == sel.asset_id)
        .where(sel.client_id.in_(client_ids), *scope_clauses(p))
        .group_by(sel.client_id)
    ).all()
    return {r[0]: Counts(*r[1:]) for r in rows}


def selected_count(db: Session, p: Proofing, client_id: uuid.UUID) -> int:
    return counts_for(db, p, [client_id]).get(client_id, Counts()).selected


def total_photos(db: Session, p: Proofing) -> int:
    return db.scalar(select(func.count(MediaAsset.id)).where(*scope_clauses(p))) or 0


def needed(p: Proofing, selected: int) -> int | None:
    """How many more photos the client must select to be allowed to submit (None = no minimum)."""
    return max(p.min_select - selected, 0) if p.min_select else None


def percent(p: Proofing, selected: int) -> int | None:
    """Progress towards the minimum (None when the studio set no minimum)."""
    if not p.min_select:
        return None
    return min(100, round(selected * 100 / p.min_select))


def deadline_passed(p: Proofing, now: datetime | None = None) -> bool:
    return p.deadline_at is not None and p.deadline_at <= (now or datetime.now(UTC))


def lock_reason(p: Proofing, c: ProofClient, now: datetime | None = None) -> str | None:
    """Why this client cannot change their selection right now (None = they can)."""
    if c.state in ("submitted", "approved"):
        return c.state
    if deadline_passed(p, now):
        return "deadline_passed"
    return None


def display_state(c: ProofClient, marks: int = 0) -> str:
    """The word the studio sees: not_opened | in_progress | reopened | submitted | approved."""
    if c.state in ("submitted", "approved"):
        return c.state
    if c.round > 1 and c.reopened_at is not None:
        return "reopened"
    if c.opened_at is None and not marks and c.last_activity_at is None:
        return "not_opened"
    return "in_progress"


def title_using(
    db: Session, *, album_id: uuid.UUID | None = None, collection_id: uuid.UUID | None = None
) -> str | None:
    """The title of a proofing that uses this album or collection, if any (it cannot be deleted
    from under the clients' selections)."""
    q = select(Proofing.title)
    q = q.where(Proofing.album_id == album_id) if album_id else q.where(Proofing.collection_id == collection_id)
    return db.scalar(q.limit(1))


def primary_of(db: Session, c: ProofClient) -> ProofClient:
    """Whose selection this client uses: their own, or the person they share it with."""
    if not c.joint_with:
        return c
    return db.get(ProofClient, c.joint_with) or c


def client_for_grant(db: Session, grant: AccessGrant) -> tuple[Proofing, ProofClient] | None:
    """The proofing and the selection a guest link opens. A studio preview of one client's page opens
    the same selection (it can only look). A second person on a shared selection gets the first
    person's."""
    cid = grant.preview_client_id if grant.preview else None
    row = db.execute(
        select(Proofing, ProofClient)
        .join(ProofClient, ProofClient.proofing_id == Proofing.id)
        .where(ProofClient.id == cid if cid else ProofClient.grant_id == grant.id)
    ).first()
    if row is None:
        return None
    return row[0], primary_of(db, row[1])


def sync_partners(db: Session, c: ProofClient) -> None:
    """Keep the second people on a shared selection in step with it (so a reminder or a deadline
    notice never asks someone to do what their partner already did). Does not commit."""
    for q in db.scalars(select(ProofClient).where(ProofClient.joint_with == c.id)):
        q.state, q.round, q.submitted_at, q.approved_at = c.state, c.round, c.submitted_at, c.approved_at
        q.reopened_at, q.reopen_note, q.client_note, q.last_activity_at = (
            c.reopened_at, c.reopen_note, c.client_note, c.last_activity_at,
        )


def lock_client(db: Session, client_id: uuid.UUID) -> ProofClient:
    """The client row, locked for the rest of the transaction and read fresh."""
    row = db.scalar(
        select(ProofClient)
        .where(ProofClient.id == client_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    return row


def _refuse_if_locked(p: Proofing, c: ProofClient, now: datetime) -> None:
    reason = lock_reason(p, c, now)
    if reason:
        code = "deadline_passed" if reason == "deadline_passed" else "locked"
        raise refuse(code, _LOCKED[reason], state=reason)


def apply_mark(
    db: Session,
    p: Proofing,
    client: ProofClient,
    asset: MediaAsset,
    fields: dict,
    now: datetime | None = None,
) -> ProofSelection | None:
    """Set a client's choice / favourite / note for ONE photo. `fields` holds only what the client
    sent; `choice: None` clears the choice. A mark that says nothing any more is deleted. Does not
    commit."""
    now = now or datetime.now(UTC)
    c = lock_client(db, client.id)
    _refuse_if_locked(p, c, now)
    row = db.get(ProofSelection, (c.id, asset.id))
    cur = row.choice if row else None
    choice = fields.get("choice", cur)
    favorite = fields.get("favorite", row.favorite if row else False)
    note = fields.get("note", row.note if row else None)

    if (
        choice == "selected"
        and cur != "selected"
        and p.max_select
        and selected_count(db, p, c.id) >= p.max_select
    ):
        raise refuse(
            "max_reached",
            f"You can select up to {p.max_select} photos. Remove one before you add another.",
            maximum=p.max_select,
        )
    empty = choice is None and not favorite and note is None
    if row is None:
        if not empty:
            marked = db.scalar(
                select(func.count()).select_from(ProofSelection).where(ProofSelection.client_id == c.id)
            )
            if (marked or 0) >= MAX_MARKS_PER_CLIENT:
                raise refuse(
                    "too_many_marks", f"At most {MAX_MARKS_PER_CLIENT} photos can be marked."
                )
            row = ProofSelection(
                client_id=c.id,
                asset_id=asset.id,
                event_id=c.event_id,
                choice=choice,
                favorite=favorite,
                note=note,
            )
            db.add(row)
    elif empty:
        db.delete(row)
        row = None
    else:
        row.choice, row.favorite, row.note, row.updated_at = choice, favorite, note, now
    c.last_activity_at = now
    if c.opened_at is None:
        c.opened_at = now
    return row


def submit(
    db: Session, p: Proofing, client: ProofClient, event: Event, note: str | None, now=None
) -> ProofSubmission:
    """Freeze the client's selection. Does not commit."""
    now = now or datetime.now(UTC)
    c = lock_client(db, client.id)
    _refuse_if_locked(p, c, now)
    rows = db.execute(
        select(ProofSelection.asset_id, MediaAsset.original_filename, ProofSelection.note)
        .join(MediaAsset, MediaAsset.id == ProofSelection.asset_id)
        .where(
            ProofSelection.client_id == c.id, ProofSelection.choice == "selected", *scope_clauses(p)
        )
        .order_by(MediaAsset.original_filename, MediaAsset.id)
    ).all()
    n = len(rows)
    if n == 0:
        raise refuse("nothing_selected", "Select at least one photo before you submit.")
    if p.min_select and n < p.min_select:
        raise refuse(
            "below_minimum",
            f"Select {p.min_select - n} more photo{'s' if p.min_select - n != 1 else ''} "
            f"(at least {p.min_select}) before you submit.",
            needed=p.min_select - n,
            minimum=p.min_select,
        )
    if p.max_select and n > p.max_select:
        raise refuse(
            "above_maximum",
            f"You have selected {n - p.max_select} more than the {p.max_select} allowed. "
            "Remove some before you submit.",
            maximum=p.max_select,
        )
    sub = ProofSubmission(
        client_id=c.id,
        event_id=c.event_id,
        round=c.round,
        submitted_at=now,
        selected_count=n,
        snapshot=[{"asset_id": str(a), "filename": f, "note": nt} for a, f, nt in rows],
        client_note=note,
    )
    db.add(sub)
    c.state, c.submitted_at, c.client_note, c.last_activity_at = "submitted", now, note, now
    audit(
        db,
        "proofing.submit",
        org_id=c.org_id,
        event_id=c.event_id,
        actor=None,
        object_type="proof_client",
        object_id=c.id,
        proofing_id=str(p.id),
        selected=n,
        round=c.round,
    )
    sync_partners(db, c)
    # the title and body are copied into e-mail: no client name, no photo, only where to look
    notifications.notify(
        db,
        c.org_id,
        removals.recipients(db, event),
        "proofing.submitted",
        "A client submitted their photo selection",
        body=event.name,
        link=f"/app/events/{event.id}/proofing/{p.id}",
    )
    return sub


def latest_submission(db: Session, client_id: uuid.UUID) -> ProofSubmission | None:
    return db.scalar(
        select(ProofSubmission)
        .where(ProofSubmission.client_id == client_id)
        .order_by(ProofSubmission.round.desc())
        .limit(1)
    )


def approve(db: Session, client: ProofClient, user_id: uuid.UUID, now=None) -> None:
    """The studio accepts a submitted selection. Does not commit."""
    now = now or datetime.now(UTC)
    c = lock_client(db, client.id)
    if c.state != "submitted":
        raise refuse("not_submitted", "Only a submitted selection can be approved.")
    c.state, c.approved_at = "approved", now
    sub = latest_submission(db, c.id)
    if sub is not None:
        sub.resolution, sub.resolved_at, sub.resolved_by = "approved", now, user_id
    sync_partners(db, c)


def reopen(db: Session, client: ProofClient, user_id: uuid.UUID, note: str | None, now=None) -> None:
    """Give a submitted or approved selection back to the client for another round. Does not commit."""
    now = now or datetime.now(UTC)
    c = lock_client(db, client.id)
    if c.state == "open":
        raise refuse("not_submitted", "This selection is already open for changes.")
    sub = latest_submission(db, c.id)
    if sub is not None:
        sub.resolution, sub.resolved_at, sub.resolved_by = "reopened", now, user_id
    c.state, c.round, c.reopened_at, c.reopen_note = "open", c.round + 1, now, note
    c.approved_at = None
    sync_partners(db, c)
