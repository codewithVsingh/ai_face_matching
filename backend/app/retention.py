"""Retention sweeps: remove guest-side derived data when its reason to exist has ended.

Run periodically by the worker (and callable from tests). Idempotent.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app import exports
from app.crm.erase import ERASED_NAME, erase_contact
from app.models import (
    ConsentRecord,
    Contact,
    CrmLead,
    CrmNote,
    Event,
    Favorite,
    GuestMatch,
    GuestSession,
    Organization,
    RsvpResponse,
)

# Ended sessions are kept this long (for support/audit context) before the row itself is removed.
SESSION_ROW_GRACE = timedelta(days=7)


def purge_guest_data(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Matches, favourites and consent of expired/revoked guest sessions; old session rows.

    Consent *records* are evidence and are kept (they hold no biometric data and no identifiers),
    but a consent whose session ended is marked ended (`withdrawn_at`)."""
    now = now or datetime.now(UTC)
    dead = select(GuestSession.id).where(
        or_(GuestSession.revoked_at.is_not(None), GuestSession.expires_at <= now)
    )
    matches = db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id.in_(dead))).rowcount
    favorites = db.execute(delete(Favorite).where(Favorite.guest_session_id.in_(dead))).rowcount
    consents = db.execute(
        update(ConsentRecord)
        .where(ConsentRecord.guest_session_id.in_(dead), ConsentRecord.withdrawn_at.is_(None))
        .values(withdrawn_at=now)
    ).rowcount
    old = now - SESSION_ROW_GRACE
    # a session row takes its download ZIPs with it (cascade), so their files must be queued for
    # removal first; the worker's tombstone sweep deletes them
    gone = db.scalars(
        select(GuestSession.id).where(
            or_(GuestSession.expires_at <= old, GuestSession.revoked_at <= old)
        )
    ).all()
    zips = len(exports.expire_for_sessions(db, gone))
    db.flush()  # save those changes BEFORE the bulk delete below removes the rows they touch
    sessions = db.execute(
        delete(GuestSession).where(
            or_(GuestSession.expires_at <= old, GuestSession.revoked_at <= old)
        )
    ).rowcount
    db.commit()
    return {
        "matches": matches,
        "favorites": favorites,
        "consents_ended": consents,
        "sessions": sessions,
        "downloads_removed": zips,
    }


# ---- what a studio chose not to keep for ever (22.2) ----------------------------------------------
RETENTION_KEYS = ("archive_events_days", "delete_rsvp_days", "delete_enquiry_days", "erase_contact_days")


def settings_of(org: Organization) -> dict[str, int | None]:
    chosen = (org.settings or {}).get("retention") or {}
    return {k: chosen.get(k) for k in RETENTION_KEYS}


def studio_sweep(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Carry out each workspace's own retention choices. Nothing is chosen by default, and photos are
    never deleted: an old event is archived (closed to guests, face data removed)."""
    from app.api.events import _set_state  # the same steps as the Archive button

    now = now or datetime.now(UTC)
    done = {"events_archived": 0, "replies_deleted": 0, "enquiries_cleared": 0, "contacts_erased": 0}
    orgs = db.scalars(
        select(Organization).where(
            Organization.settings.has_key("retention"), Organization.deleted_at.is_(None)
        )
    ).all()
    for org in orgs:
        chosen = settings_of(org)
        event_day = func.coalesce(Event.end_date, Event.event_date)
        if days := chosen["archive_events_days"]:
            for event in db.scalars(
                select(Event).where(
                    Event.org_id == org.id, Event.state == "active",
                    event_day < (now - timedelta(days=days)).date(),
                )
            ).all():
                _set_state(db, event, "archived", None)
                done["events_archived"] += 1
        if days := chosen["delete_rsvp_days"]:
            over = select(Event.id).where(Event.org_id == org.id, event_day < (now - timedelta(days=days)).date())
            done["replies_deleted"] += db.execute(
                delete(RsvpResponse).where(RsvpResponse.event_id.in_(over))
            ).rowcount
        if days := chosen["delete_enquiry_days"]:
            stale = db.scalars(
                select(CrmLead).where(
                    CrmLead.org_id == org.id, CrmLead.stage == "lost", CrmLead.name != ERASED_NAME,
                    func.coalesce(CrmLead.closed_at, CrmLead.updated_at) < now - timedelta(days=days),
                )
            ).all()
            for lead in stale:  # the figures stay; the person's details go
                db.execute(delete(CrmNote).where(CrmNote.org_id == org.id, CrmNote.lead_id == lead.id))
                lead.name = ERASED_NAME
                lead.email = lead.phone = lead.message = lead.location = lead.source_detail = None
                done["enquiries_cleared"] += 1
        if days := chosen["erase_contact_days"]:
            for contact in db.scalars(
                select(Contact).where(
                    Contact.org_id == org.id, Contact.erased_at.is_(None),
                    Contact.archived_at < now - timedelta(days=days),
                )
            ).all():
                erase_contact(db, contact)
                done["contacts_erased"] += 1
        db.commit()
    return done

