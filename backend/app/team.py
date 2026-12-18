"""Team rules for a workspace: invitations, role changes, removal (Phase 8).

Everything that can escalate privilege or lock a workspace out of itself is decided HERE, on the
server, from `app.permissions`:

* an actor can only hand out / change / remove roles `permissions` allows it to (an admin cannot
  create or touch owners or other admins, nobody can promote themselves);
* the last remaining owner can never be demoted, removed or leave;
* invitation tokens are random, only their hash is stored, they expire and work exactly once.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import mailer, mailtext, notifications, outbox, permissions
from app.audit import audit
from app.billing import entitlements
from app.config import get_settings
from app.models import (
    Event,
    EventAssignment,
    Membership,
    Organization,
    User,
    WorkspaceInvitation,
)
from app.security import new_token


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _forbidden(message: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, message)


def _gone(message: str) -> HTTPException:
    return HTTPException(status.HTTP_410_GONE, message)


@dataclass
class Created:
    invitation: WorkspaceInvitation
    token: str  # shown once to the inviter, never stored
    # what happened to the e-mail copy: queued | not_configured | limit_reached | invalid_address
    email: str = "not_configured"


# ---- invitations -------------------------------------------------------------------------------
INVITATION_MAIL = "team.invitation"


def _mail_invitation(
    db: Session, org_id: uuid.UUID, actor: User, inv: WorkspaceInvitation, token: str
) -> str:
    """E-mail the link as well (the inviter still gets it on screen). At most N invitation mails per
    workspace per day, so a stolen account cannot turn the platform into a mail cannon; the text is
    fixed. The link is wiped from the outbox as soon as the mail is sent."""
    if not mailer.configured():
        return "not_configured"
    cap = get_settings().mail_invitations_per_org_per_day
    if outbox.count_recent(db, org_id, INVITATION_MAIL) >= cap:
        return "limit_reached"
    org = db.get(Organization, org_id)
    subject, body = mailtext.invitation(
        org.name if org else "a workspace",
        actor.display_name,
        permissions.ROLE_LABELS[inv.role],
        f"/invite/{token}",
        get_settings().invitation_ttl_days,
    )
    return outbox.enqueue(
        db,
        kind=INVITATION_MAIL,
        to_email=inv.email,
        subject=subject,
        body=body,
        org_id=org_id,
        dedupe_key=f"invitation:{inv.id}",
    )


def invite(
    db: Session,
    org_id: uuid.UUID,
    actor: User,
    actor_role: str,
    email: str,
    role: str,
    granted_permissions: list[str] | None = None,
) -> Created:
    if role not in permissions.ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown role")
    if not permissions.may_assign(actor_role, role):
        raise _forbidden("Your role cannot invite people with that role.")
    clean_perms: list[str] = []
    if granted_permissions:
        if actor_role != "owner":
            raise _forbidden("Only a studio owner can grant feature permissions.")
        try:
            clean_perms = permissions.validate_grants(granted_permissions)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    email = email.strip().lower()
    already = db.scalar(
        select(Membership.user_id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == org_id, User.email == email)
    )
    if already is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That person is already a member.")
    # a fresh link replaces an earlier pending one for the same address
    db.execute(
        update(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.org_id == org_id,
            WorkspaceInvitation.email == email,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    try:  # Phase 22: the plan's team seats (an open invitation holds a seat)
        entitlements.check_new_seat(db, db.get(Organization, org_id))
    except entitlements.PlanLimit as exc:
        db.rollback()
        raise exc.http() from None
    token = new_token()
    inv = WorkspaceInvitation(
        org_id=org_id,
        email=email,
        role=role,
        permissions=clean_perms if role != "owner" else [],
        token_hash=hash_token(token),
        invited_by=actor.id,
        expires_at=datetime.now(UTC) + timedelta(days=get_settings().invitation_ttl_days),
    )
    db.add(inv)
    db.flush()
    audit(
        db,
        "team.invite",
        org_id=org_id,
        actor=actor.id,
        object_type="invitation",
        object_id=inv.id,
        role=role,
    )
    return Created(inv, token, _mail_invitation(db, org_id, actor, inv, token))


def revoke_invitation(
    db: Session, org_id: uuid.UUID, actor: User, actor_role: str, invitation_id: uuid.UUID
) -> None:
    inv = db.scalar(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.id == invitation_id, WorkspaceInvitation.org_id == org_id)
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    if inv.accepted_at is not None or inv.revoked_at is not None:
        return  # already settled; revoking twice is harmless
    if not permissions.may_assign(actor_role, inv.role):
        raise _forbidden("Your role cannot revoke that invitation.")
    inv.revoked_at = datetime.now(UTC)
    audit(
        db,
        "team.invite_revoked",
        org_id=org_id,
        actor=actor.id,
        object_type="invitation",
        object_id=inv.id,
    )


def find_invitation(db: Session, token: str, *, lock: bool = False) -> WorkspaceInvitation:
    q = select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == hash_token(token))
    if lock:
        q = q.with_for_update()
    inv = db.scalar(q)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This invitation link is not valid.")
    return inv


def check_usable(inv: WorkspaceInvitation) -> None:
    if inv.revoked_at is not None:
        raise _gone("This invitation was withdrawn.")
    if inv.accepted_at is not None:
        raise _gone("This invitation was already used.")
    if inv.expires_at <= datetime.now(UTC):
        raise _gone("This invitation has expired. Ask for a new link.")


def accept(db: Session, inv: WorkspaceInvitation, user: User) -> Organization:
    """Turn a valid invitation into a membership for `user` (caller holds the row lock)."""
    check_usable(inv)
    if inv.email != user.email:
        raise _forbidden(
            "This invitation was sent to a different e-mail address. Sign in with that address."
        )
    org = db.get(Organization, inv.org_id)
    if org is None:  # workspace vanished
        raise _gone("This workspace no longer exists.")
    if db.get(Membership, (inv.org_id, user.id)) is not None:
        inv.accepted_at = datetime.now(UTC)
        inv.accepted_by = user.id
        return org
    db.add(
        Membership(
            org_id=inv.org_id,
            user_id=user.id,
            role=inv.role,
            permissions=permissions.normalize_grants(inv.permissions) if inv.role != "owner" else [],
        )
    )
    inv.accepted_at = datetime.now(UTC)
    inv.accepted_by = user.id
    audit(
        db,
        "team.joined",
        org_id=inv.org_id,
        actor=user.id,
        object_type="user",
        object_id=user.id,
        role=inv.role,
    )
    notifications.notify(
        db,
        inv.org_id,
        notifications.admins_of(db, inv.org_id),
        "team.joined",
        f"{user.display_name} joined {org.name}",
        body=f"Role: {permissions.ROLE_LABELS[inv.role]}",
        link="/app/team",
        skip=user.id,
    )
    return org


# ---- roles and removal ---------------------------------------------------------------------------
def _members_locked(db: Session, org_id: uuid.UUID) -> list[Membership]:
    return list(db.scalars(select(Membership).where(Membership.org_id == org_id).with_for_update()))


def _owner_count(members: list[Membership]) -> int:
    return sum(1 for m in members if m.role == "owner")


def change_role(
    db: Session, org_id: uuid.UUID, actor: User, actor_role: str, target_id: uuid.UUID, role: str
) -> Membership:
    if role not in permissions.ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown role")
    members = _members_locked(db, org_id)  # serialises concurrent team changes
    target = next((m for m in members if m.user_id == target_id), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if target.role == role:
        return target
    if target_id == actor.id:
        # only an owner may step down, and only while another owner remains
        if actor_role != "owner":
            raise _forbidden("You cannot change your own role.")
    elif not permissions.may_manage(actor_role, target.role):
        raise _forbidden("Your role cannot change this member.")
    if not permissions.may_assign(actor_role, role):
        raise _forbidden("Your role cannot assign that role.")
    if target.role == "owner" and _owner_count(members) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A workspace needs at least one owner. Make someone else an owner first.",
        )
    old = target.role
    target.role = role
    target.permissions = []  # grants were made for the old role: a new role starts view-only
    audit(
        db,
        "team.role_changed",
        org_id=org_id,
        actor=actor.id,
        object_type="user",
        object_id=target_id,
        old_role=old,
        new_role=role,
    )
    notifications.notify(
        db,
        org_id,
        [target_id],
        "team.role_changed",
        "Your role changed",
        body=f"You are now: {permissions.ROLE_LABELS[role]}",
        link="/app/team",
        skip=actor.id,
    )
    return target


def set_member_permissions(
    db: Session,
    org_id: uuid.UUID,
    actor: User,
    actor_role: str,
    target_id: uuid.UUID,
    raw_permissions: list[str],
) -> Membership:
    if actor_role != "owner":
        raise _forbidden("Only a studio owner can edit member permissions.")
    members = _members_locked(db, org_id)
    target = next((m for m in members if m.user_id == target_id), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if target.role == "owner":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Studio owners always have full permissions."
        )
    try:
        clean = permissions.validate_grants(raw_permissions)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    target.permissions = clean
    audit(
        db,
        "team.permissions_updated",
        org_id=org_id,
        actor=actor.id,
        object_type="user",
        object_id=target_id,
        permissions=clean,
    )
    return target


def remove_member(
    db: Session, org_id: uuid.UUID, actor: User, actor_role: str, target_id: uuid.UUID
) -> None:
    members = _members_locked(db, org_id)
    target = next((m for m in members if m.user_id == target_id), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    leaving = target_id == actor.id
    if not leaving and not permissions.may_manage(actor_role, target.role):
        raise _forbidden("Your role cannot remove this member.")
    if target.role == "owner" and _owner_count(members) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The last owner cannot leave or be removed. Make someone else an owner first.",
        )
    org_name = (
        db.scalar(select(Organization.name).where(Organization.id == org_id)) or "the workspace"
    )
    removed = db.get(User, target_id)
    db.execute(  # their per-event assignments go with the membership
        delete(EventAssignment).where(
            EventAssignment.org_id == org_id, EventAssignment.user_id == target_id
        )
    )
    db.delete(target)
    audit(
        db,
        "team.left" if leaving else "team.removed",
        org_id=org_id,
        actor=actor.id,
        object_type="user",
        object_id=target_id,
        role=target.role,
    )
    notifications.notify(
        db,
        org_id,
        notifications.admins_of(db, org_id),
        "team.left" if leaving else "team.removed",
        f"{removed.display_name if removed else 'A member'} "
        f"{'left' if leaving else 'was removed from'} {org_name}",
        link="/app/team",
        skip=actor.id,
    )


def member_count(db: Session, org_id: uuid.UUID) -> int:
    return int(
        db.scalar(select(func.count()).select_from(Membership).where(Membership.org_id == org_id))
        or 0
    )


# ---- per-event assignment (Phase 9) -------------------------------------------------------------
def event_assign(
    db: Session,
    event: Event,
    user_id: uuid.UUID,
    actor: uuid.UUID,
    expires_at: datetime | None = None,
) -> bool:
    """Assign a workspace member to one event, optionally until a date (22.7). Idempotent; True when a
    new assignment was made (an existing one only gets its end date changed). The caller has already
    checked that the person may be assigned and commits."""
    row = db.scalar(
        select(EventAssignment).where(
            EventAssignment.event_id == event.id, EventAssignment.user_id == user_id
        )
    )
    if row is not None:
        if row.expires_at != expires_at:
            row.expires_at = expires_at
            audit(db, "event.assign_changed", org_id=event.org_id, event_id=event.id, actor=actor,
                  object_type="user", object_id=user_id, until=expires_at.isoformat() if expires_at else None)
        return False
    db.add(
        EventAssignment(
            org_id=event.org_id, event_id=event.id, user_id=user_id, assigned_by=actor, expires_at=expires_at
        )
    )
    audit(
        db,
        "event.assign",
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="user",
        object_id=user_id,
    )
    notifications.notify(
        db,
        event.org_id,
        [user_id],
        "team.assigned",
        "You were assigned to an event",
        body=event.name,
        link=f"/app/events/{event.id}",
        skip=actor,
    )
    return True


def expire_assignments(db: Session, now: datetime | None = None) -> int:
    """Remove assignments whose end date has passed and tell the person. Access was already refused from
    that moment; this tidies the rows and the notices."""
    now = now or datetime.now(UTC)
    rows = db.scalars(
        select(EventAssignment).where(EventAssignment.expires_at.is_not(None), EventAssignment.expires_at <= now)
    ).all()
    for row in rows:
        event = db.get(Event, row.event_id)
        db.delete(row)
        audit(db, "event.assignment_expired", org_id=row.org_id, event_id=row.event_id, actor=None,
              object_type="user", object_id=row.user_id)
        notifications.notify(
            db, row.org_id, [row.user_id], "team.unassigned", "Your time on an event has ended",
            body=event.name if event else "", link="/app",
        )
    if rows:
        db.commit()
    return len(rows)


def event_unassign(db: Session, event: Event, user_id: uuid.UUID, actor: uuid.UUID) -> bool:
    """Remove the assignment. Access ends with the next request (it is checked every time)."""
    row = db.scalar(
        select(EventAssignment).where(
            EventAssignment.event_id == event.id, EventAssignment.user_id == user_id
        )
    )
    if row is None:
        return False
    db.delete(row)
    audit(
        db,
        "event.unassign",
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="user",
        object_id=user_id,
    )
    notifications.notify(
        db,
        event.org_id,
        [user_id],
        "team.unassigned",
        "You were removed from an event",
        body=event.name,
        link="/app",
        skip=actor,
    )
    return True
