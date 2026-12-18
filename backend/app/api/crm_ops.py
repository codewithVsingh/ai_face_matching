"""Phase 19: the studio's operations - jobs (and how a job becomes an event), team allocation, the
nine-step progress of a job, appointments, the calendar and equipment.

A job is a confirmed assignment for a client (a contact). It owns the link to its event
(`job.event_id`): creating the event from a job fills in the dates, venue and client details and
assigns the job's team, so nothing is typed twice. Whether a job is "at the photos stage" or "waiting
for payment" is never stored: it is read from the event, its proofings, its guest link and the job's
invoices every time."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select

from app import mailtokens, permissions
from app.audit import audit
from app.billing import keepsake
from app.crm import docs as crmdocs
from app.crm.common import (
    conflict,
    gate,
    holds,
    invalid,
    line,
    log,
    not_found,
    opt_block,
    opt_line,
    plan_writes,
    settings_of,
)
from app.deps import CurrentUser, DbSession, load_event, load_membership
from app.invitations import _esc, _fold  # the one iCalendar line-escaping/folding implementation
from app.models import (
    AccessGrant,
    Appointment,
    Contact,
    CrmDoc,
    CrmLead,
    CrmNote,
    Equipment,
    EquipmentBooking,
    Event,
    Job,
    JobAssignment,
    MediaAsset,
    Membership,
    Organization,
    ProofClient,
    Proofing,
    User,
)
from app.ratelimit import enforce
from app.team import event_assign as team_assign

router = APIRouter(prefix="/api/workspaces/{org_id}/crm", tags=["crm"], dependencies=[Depends(plan_writes)])
events_router = APIRouter(prefix="/api/events", tags=["crm"], dependencies=[Depends(plan_writes)])


def _zone(v: str) -> str:
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError("Unknown time zone") from None
    return v


# =========================================================================================
# jobs
# =========================================================================================
JobState = Literal["booked", "completed", "cancelled"]


class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_id: uuid.UUID
    lead_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=320)
    shoot_start: date | None = None
    shoot_end: date | None = None
    venue: str | None = Field(default=None, max_length=200)
    delivery_due: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 160)
        if not v:
            raise ValueError("Give the job a name")
        return v


class JobPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=320)
    shoot_start: date | None = None
    shoot_end: date | None = None
    venue: str | None = Field(default=None, max_length=200)
    delivery_due: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    state: JobState | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = line(v, 160)
        if not v:
            raise ValueError("Give the job a name")
        return v


class AssignmentOut(BaseModel):
    id: uuid.UUID
    kind: Literal["member", "freelancer"]
    user_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    name: str
    role_label: str
    fee_minor: int | None  # only for finance.view


class JobOut(BaseModel):
    id: uuid.UUID
    name: str
    state: str
    contact_id: uuid.UUID
    contact_name: str
    lead_id: uuid.UUID | None
    event_id: uuid.UUID | None
    event_name: str | None
    shoot_start: date | None
    shoot_end: date | None
    venue: str | None
    delivery_due: date | None
    notes: str | None
    assignments: list[AssignmentOut]
    created_at: datetime


def load_job(db, org_id, job_id, *, lock: bool = False) -> Job:
    q = select(Job).where(Job.id == job_id, Job.org_id == org_id)
    if lock:
        q = q.with_for_update()
    j = db.scalar(q)
    if j is None:
        raise not_found("Job")
    return j


def jobs_out(db, rows: list[Job], *, fees: bool) -> list[JobOut]:
    if not rows:
        return []
    ids = [j.id for j in rows]
    contacts = dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_({j.contact_id for j in rows}))).all())
    ev_ids = [j.event_id for j in rows if j.event_id]
    events = dict(db.execute(select(Event.id, Event.name).where(Event.id.in_(ev_ids))).all()) if ev_ids else {}
    asg = list(db.scalars(select(JobAssignment).where(JobAssignment.job_id.in_(ids)).order_by(JobAssignment.created_at)))
    user_ids = [a.user_id for a in asg if a.user_id]
    users = dict(db.execute(select(User.id, User.display_name).where(User.id.in_(user_ids))).all()) if user_ids else {}
    contact_ids = [a.contact_id for a in asg if a.contact_id]
    freelancers = (
        dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_(contact_ids))).all()) if contact_ids else {}
    )
    by_job: dict[uuid.UUID, list[AssignmentOut]] = {}
    for a in asg:
        by_job.setdefault(a.job_id, []).append(
            AssignmentOut(
                id=a.id,
                kind="member" if a.user_id else "freelancer",
                user_id=a.user_id,
                contact_id=a.contact_id,
                name=users.get(a.user_id) if a.user_id else freelancers.get(a.contact_id, ""),
                role_label=a.role_label,
                fee_minor=a.fee_minor if fees else None,
            )
        )
    return [
        JobOut(
            id=j.id,
            name=j.name,
            state=j.state,
            contact_id=j.contact_id,
            contact_name=contacts.get(j.contact_id, ""),
            lead_id=j.lead_id,
            event_id=j.event_id,
            event_name=events.get(j.event_id),
            shoot_start=j.shoot_start,
            shoot_end=j.shoot_end,
            venue=j.venue,
            delivery_due=j.delivery_due,
            notes=j.notes,
            assignments=by_job.get(j.id, []),
            created_at=j.created_at,
        )
        for j in rows
    ]


def _one_job(db, j: Job, m: Membership) -> JobOut:
    return jobs_out(db, [j], fees=holds(m, "finance.view"))[0]


def _check_contact(db, org_id, contact_id) -> Contact:
    c = db.scalar(select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id))
    if c is None:
        raise invalid("Choose a client from this workspace")
    if c.erased_at is not None:
        raise conflict("This client's details were erased")
    return c


def _check_dates(start, end) -> None:
    if start and end and end < start:
        raise invalid("The shoot cannot end before it starts")


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    state: JobState | None = None,
    contact_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[JobOut]:
    m = gate(db, user, org_id, "crm.view")
    stmt = select(Job).where(Job.org_id == org_id)
    if state:
        stmt = stmt.where(Job.state == state)
    if contact_id:
        stmt = stmt.where(Job.contact_id == contact_id)
    if q:
        stmt = stmt.where(Job.name.ilike(f"%{q.strip()}%"))
    rows = list(db.scalars(stmt.order_by(Job.shoot_start.desc().nulls_last(), Job.created_at.desc()).limit(limit)))
    return jobs_out(db, rows, fees=holds(m, "finance.view"))


@router.post("/jobs", response_model=JobOut, status_code=status.HTTP_201_CREATED)
def create_job(org_id: uuid.UUID, body: JobIn, user: CurrentUser, db: DbSession) -> JobOut:
    m = gate(db, user, org_id, "crm.manage")
    _check_contact(db, org_id, body.contact_id)
    _check_dates(body.shoot_start, body.shoot_end)
    lead = None
    if body.lead_id:
        lead = db.scalar(select(CrmLead).where(CrmLead.id == body.lead_id, CrmLead.org_id == org_id))
        if lead is None:
            raise not_found("Lead")
    j = Job(
        org_id=org_id,
        contact_id=body.contact_id,
        lead_id=body.lead_id,
        name=body.name,
        shoot_start=body.shoot_start,
        shoot_end=body.shoot_end or body.shoot_start,
        venue=opt_line(body.venue, 200),
        delivery_due=body.delivery_due,
        notes=opt_block(body.notes, 2000),
        created_by=user.id,
    )
    db.add(j)
    db.flush()
    if lead is not None and lead.stage != "won":
        from app.api.crm_core import set_stage

        set_stage(lead, "won")  # booking a job is what winning an enquiry means
    log(db, user, org_id, "crm.job_create", "job", j.id)
    out = _one_job(db, j, m)
    db.commit()
    return out


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(org_id: uuid.UUID, job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> JobOut:
    m = gate(db, user, org_id, "crm.view")
    return _one_job(db, load_job(db, org_id, job_id), m)


@router.patch("/jobs/{job_id}", response_model=JobOut)
def patch_job(org_id: uuid.UUID, job_id: uuid.UUID, body: JobPatch, user: CurrentUser, db: DbSession) -> JobOut:
    m = gate(db, user, org_id, "crm.manage")
    j = load_job(db, org_id, job_id)
    ch = body.model_dump(exclude_unset=True)
    if "contact_id" in ch:
        if ch["contact_id"] is None:
            raise invalid("A job needs a client")
        _check_contact(db, org_id, ch["contact_id"])
    start = ch.get("shoot_start", j.shoot_start)
    end = ch.get("shoot_end", j.shoot_end)
    _check_dates(start, end)
    for k, v in ch.items():
        if k == "venue":
            v = opt_line(v, 200)
        elif k == "notes":
            v = opt_block(v, 2000)
        elif k in ("name", "state") and v is None:
            continue
        setattr(j, k, v)
    log(db, user, org_id, "crm.job_update", "job", j.id, fields=sorted(ch))
    out = _one_job(db, j, m)
    db.commit()
    return out


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(org_id: uuid.UUID, job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    j = load_job(db, org_id, job_id)
    issued = db.scalar(
        select(func.count()).select_from(CrmDoc).where(CrmDoc.job_id == j.id, CrmDoc.state != "draft")
    )
    if issued:
        raise conflict("This job has issued documents: cancel it instead of deleting it")
    db.delete(j)
    log(db, user, org_id, "crm.job_delete", "job", job_id)
    db.commit()


# ---- team allocation ---------------------------------------------------------------------------
class AssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None  # a freelancer or vendor without a login
    role_label: str = Field(default="Photographer", min_length=1, max_length=120)
    fee_minor: int = Field(default=0, ge=0, le=10**12)

    @field_validator("role_label")
    @classmethod
    def _role(cls, v: str) -> str:
        return line(v, 60) or "Photographer"


class AssignOut(BaseModel):
    job: JobOut
    warnings: list[str]


@router.post("/jobs/{job_id}/assignments", response_model=AssignOut, status_code=status.HTTP_201_CREATED)
def assign_to_job(
    org_id: uuid.UUID, job_id: uuid.UUID, body: AssignIn, user: CurrentUser, db: DbSession
) -> AssignOut:
    m = gate(db, user, org_id, "crm.manage")
    if (body.user_id is None) == (body.contact_id is None):
        raise invalid("Choose either a team member or a freelancer")
    if body.fee_minor and not holds(m, "finance.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    j = load_job(db, org_id, job_id, lock=True)
    name = ""
    if body.user_id:
        mem = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == body.user_id))
        if mem is None:
            raise invalid("That person is not in this workspace")
        name = db.scalar(select(User.display_name).where(User.id == body.user_id)) or ""
        dup = db.scalar(select(JobAssignment.id).where(JobAssignment.job_id == j.id, JobAssignment.user_id == body.user_id))
    else:
        fc = db.scalar(select(Contact).where(Contact.id == body.contact_id, Contact.org_id == org_id))
        if fc is None or fc.kind not in ("freelancer", "vendor"):
            raise invalid("Choose a freelancer or vendor from your contacts")
        name = fc.name
        dup = db.scalar(select(JobAssignment.id).where(JobAssignment.job_id == j.id, JobAssignment.contact_id == body.contact_id))
    if dup:
        raise conflict("Already on this job")
    db.add(
        JobAssignment(
            org_id=org_id,
            job_id=j.id,
            user_id=body.user_id,
            contact_id=body.contact_id,
            role_label=body.role_label,
            fee_minor=body.fee_minor,
        )
    )
    db.flush()
    warnings = _double_booked(db, j, body.user_id, body.contact_id, name)
    if j.event_id and body.user_id:
        _assign_to_event(db, j, user, [body.user_id])
    log(db, user, org_id, "crm.job_assign", "job", j.id, member=bool(body.user_id))
    out = AssignOut(job=_one_job(db, j, m), warnings=warnings)
    db.commit()
    return out


def _double_booked(db, j: Job, user_id, contact_id, name: str) -> list[str]:
    if not j.shoot_start:
        return []
    end = j.shoot_end or j.shoot_start
    q = (
        select(Job.name)
        .join(JobAssignment, JobAssignment.job_id == Job.id)
        .where(
            Job.org_id == j.org_id,
            Job.id != j.id,
            Job.state == "booked",
            Job.shoot_start <= end,
            func.coalesce(Job.shoot_end, Job.shoot_start) >= j.shoot_start,
        )
    )
    q = q.where(JobAssignment.user_id == user_id) if user_id else q.where(JobAssignment.contact_id == contact_id)
    return [f"{name} is also on “{n}” on those dates" for n in db.scalars(q.limit(3))]


@router.delete("/jobs/{job_id}/assignments/{assignment_id}", response_model=JobOut)
def unassign_from_job(
    org_id: uuid.UUID, job_id: uuid.UUID, assignment_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> JobOut:
    """Takes the person off the job. Their access to the event is changed on the event's Team tab."""
    m = gate(db, user, org_id, "crm.manage")
    j = load_job(db, org_id, job_id)
    a = db.scalar(select(JobAssignment).where(JobAssignment.id == assignment_id, JobAssignment.job_id == j.id))
    if a is None:
        raise not_found("Assignment")
    db.delete(a)
    db.flush()
    log(db, user, org_id, "crm.job_unassign", "job", j.id)
    out = _one_job(db, j, m)
    db.commit()
    return out


def _assign_to_event(db, job: Job, actor: User, user_ids: list[uuid.UUID]) -> int:
    """Give job members who work event-scoped roles access to the job's event (owners, admins and
    photographers already see every event)."""
    event = db.get(Event, job.event_id)
    if event is None:
        return 0
    n = 0
    for uid in user_ids:
        mem = db.scalar(select(Membership).where(Membership.org_id == job.org_id, Membership.user_id == uid))
        if mem and mem.role in permissions.EVENT_ASSIGNABLE_ROLES and team_assign(db, event, uid, actor.id):
            n += 1
    return n


# ---- job <-> event -----------------------------------------------------------------------------
class CreateEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=320)


class EventLinkOut(BaseModel):
    event_id: uuid.UUID
    assigned: int = 0


@router.post("/jobs/{job_id}/create-event", response_model=EventLinkOut, status_code=status.HTTP_201_CREATED)
def create_event_from_job(
    org_id: uuid.UUID, job_id: uuid.UUID, body: CreateEventIn, user: CurrentUser, db: DbSession
) -> EventLinkOut:
    """The connection: one click makes the event from what the studio already typed for the job."""
    gate(db, user, org_id, "crm.manage")
    load_membership(db, user, org_id, perm="events.create")
    j = load_job(db, org_id, job_id, lock=True)
    if j.event_id:
        raise conflict("This job already has an event")
    if j.state == "cancelled":
        raise conflict("A cancelled job cannot get an event")
    c = db.scalar(select(Contact).where(Contact.id == j.contact_id, Contact.org_id == org_id))
    lead = db.scalar(select(CrmLead).where(CrmLead.id == j.lead_id)) if j.lead_id else None
    name = line(body.name, 160) if body.name else j.name
    ev = Event(
        org_id=org_id,
        name=name or j.name,
        event_date=j.shoot_start,
        end_date=j.shoot_end if j.shoot_end and j.shoot_end != j.shoot_start else None,
        location=j.venue,
        event_type=lead.event_type if lead else None,
        client_name=c.name if c and c.erased_at is None else None,
        client_email=c.email if c and c.erased_at is None else None,
        client_phone=c.phone if c and c.erased_at is None else None,
        created_by=user.id,
    )
    db.add(ev)
    keepsake.start(db, db.get(Organization, org_id), ev)
    db.flush()
    j.event_id = ev.id
    audit(
        db,
        "event.create",
        org_id=org_id,
        event_id=ev.id,
        actor=user.id,
        object_type="event",
        object_id=ev.id,
        kind=ev.kind,
        from_job=True,
    )
    members = list(db.scalars(select(JobAssignment.user_id).where(JobAssignment.job_id == j.id, JobAssignment.user_id.is_not(None))))
    assigned = _assign_to_event(db, j, user, members)
    log(db, user, org_id, "crm.job_event_create", "job", j.id, event_id=str(ev.id))
    db.commit()
    return EventLinkOut(event_id=ev.id, assigned=assigned)


class LinkEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: uuid.UUID


@router.post("/jobs/{job_id}/link-event", response_model=EventLinkOut)
def link_event(
    org_id: uuid.UUID, job_id: uuid.UUID, body: LinkEventIn, user: CurrentUser, db: DbSession
) -> EventLinkOut:
    gate(db, user, org_id, "crm.manage")
    j = load_job(db, org_id, job_id, lock=True)
    if j.event_id:
        raise conflict("This job already has an event")
    ev = load_event(db, user, body.event_id)
    if ev.org_id != org_id:
        raise not_found("Event")
    taken = db.scalar(select(Job.id).where(Job.event_id == ev.id))
    if taken:
        raise conflict("That event already belongs to a job")
    j.event_id = ev.id
    members = list(db.scalars(select(JobAssignment.user_id).where(JobAssignment.job_id == j.id, JobAssignment.user_id.is_not(None))))
    assigned = _assign_to_event(db, j, user, members)
    log(db, user, org_id, "crm.job_event_link", "job", j.id, event_id=str(ev.id))
    db.commit()
    return EventLinkOut(event_id=ev.id, assigned=assigned)


@router.post("/jobs/{job_id}/unlink-event", status_code=status.HTTP_204_NO_CONTENT)
def unlink_event(org_id: uuid.UUID, job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    j = load_job(db, org_id, job_id, lock=True)
    j.event_id = None
    log(db, user, org_id, "crm.job_event_unlink", "job", j.id)
    db.commit()


class EventJobOut(BaseModel):
    job_id: uuid.UUID
    job_name: str
    state: str
    contact_id: uuid.UUID
    contact_name: str


@events_router.get("/{event_id}/crm-job", response_model=EventJobOut | None)
def event_job(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EventJobOut | None:
    """The job an event belongs to, for the chip on the event page. Empty for anyone who may not use
    the CRM (an event-scoped teammate never learns that a CRM exists)."""
    ev = load_event(db, user, event_id, roles=("owner", "admin", "photographer", "collaborator", "organizer"))
    m = db.scalar(select(Membership).where(Membership.org_id == ev.org_id, Membership.user_id == user.id))
    if m is None or not holds(m, "crm.view"):
        return None
    j = db.scalar(select(Job).where(Job.event_id == ev.id))
    if j is None:
        return None
    c = db.scalar(select(Contact).where(Contact.id == j.contact_id))
    return EventJobOut(job_id=j.id, job_name=j.name, state=j.state, contact_id=j.contact_id, contact_name=c.name if c else "")


# ---- the nine-step progress ---------------------------------------------------------------------
class Step(BaseModel):
    key: str
    label: str
    state: Literal["done", "current", "todo", "na"]
    detail: str


class ProgressOut(BaseModel):
    steps: list[Step]
    current: str | None


@router.get("/jobs/{job_id}/progress", response_model=ProgressOut)
def job_progress(org_id: uuid.UUID, job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ProgressOut:
    """Where the job stands, read from the real records (never a stored status): enquiry, follow-up,
    quotation and agreement, booking, team, event, photos and delivery, proofing, invoice and payment."""
    m = gate(db, user, org_id, "crm.view")
    j = load_job(db, org_id, job_id)
    money_ok = holds(m, "finance.view")
    steps: list[Step] = []
    lead = db.scalar(select(CrmLead).where(CrmLead.id == j.lead_id)) if j.lead_id else None

    steps.append(
        Step(key="enquiry", label="Customer enquiry", state="done" if lead else "na",
             detail=f"Came in as {lead.source.replace('_', ' ')}" if lead else "Booked without an enquiry")
    )
    if lead:
        past = lead.stage in ("contacted", "quoted", "won")
        steps.append(Step(key="follow_up", label="Lead and follow-up", state="done" if past else "current",
                          detail=f"Lead is {lead.stage}"))
    else:
        steps.append(Step(key="follow_up", label="Lead and follow-up", state="na", detail="No lead"))

    cond = [CrmDoc.job_id == j.id]
    if j.lead_id:
        cond.append(CrmDoc.lead_id == j.lead_id)
    docs = list(db.scalars(select(CrmDoc).where(CrmDoc.org_id == org_id, CrmDoc.state == "issued", or_(*cond))))
    quotes = [d for d in docs if d.kind == "quote"]
    contracts = [d for d in docs if d.kind == "contract"]
    invoices = [d for d in docs if d.kind == "invoice"]
    bits, open_ = [], False
    for d in quotes:
        bits.append(f"Quotation {d.number} {d.decision or 'awaiting reply'}")
        open_ |= d.decision != "accepted"
    for d in contracts:
        bits.append(f"Contract {d.number} {'agreed' if d.decision == 'agreed' else 'awaiting agreement'}")
        open_ |= d.decision != "agreed"
    steps.append(
        Step(key="agreement", label="Quotation and agreement",
             state=("current" if open_ else "done") if bits else "todo",
             detail="; ".join(bits) or "Nothing issued yet")
    )
    steps.append(
        Step(key="booking", label="Confirmed booking", state="na" if j.state == "cancelled" else "done",
             detail="Cancelled" if j.state == "cancelled" else f"Job is {j.state}")
    )
    team = db.scalar(select(func.count()).select_from(JobAssignment).where(JobAssignment.job_id == j.id)) or 0
    steps.append(Step(key="team", label="Team allocation", state="done" if team else "todo",
                      detail=f"{team} on the job" if team else "Nobody allocated yet"))
    ev = db.get(Event, j.event_id) if j.event_id else None
    steps.append(Step(key="event", label="Event creation", state="done" if ev else "todo",
                      detail=ev.name if ev else "No event yet"))

    if ev:
        total = db.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.event_id == ev.id, MediaAsset.deleted_at.is_(None))) or 0
        ready = db.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.event_id == ev.id, MediaAsset.deleted_at.is_(None), MediaAsset.status == "ready")) or 0
        live = db.scalar(
            select(func.count()).select_from(AccessGrant).where(
                AccessGrant.event_id == ev.id, AccessGrant.revoked_at.is_(None), AccessGrant.preview.is_(False)
            )
        ) or 0
        st = "done" if (ready and live) else ("current" if total else "todo")
        steps.append(Step(key="delivery", label="Photo upload and delivery", state=st,
                          detail=f"{ready} of {total} photos ready; guest link {'live' if live else 'not shared yet'}"))
        clients = list(db.scalars(select(ProofClient.state).join(Proofing, Proofing.id == ProofClient.proofing_id).where(Proofing.event_id == ev.id)))
        proofings = (
            db.scalar(select(func.count()).select_from(Proofing).where(Proofing.event_id == ev.id)) or 0
        )
        if not clients and not proofings:
            steps.append(Step(key="proofing", label="Client proofing and approval", state="na", detail="No proofing for this event"))
        elif not clients:
            steps.append(Step(key="proofing", label="Client proofing and approval", state="current", detail="A proofing is set up; no client has been invited yet"))
        else:
            approved = sum(1 for s in clients if s == "approved")
            submitted = sum(1 for s in clients if s == "submitted")
            steps.append(Step(key="proofing", label="Client proofing and approval",
                              state="done" if approved == len(clients) else "current",
                              detail=f"{approved} of {len(clients)} clients approved" + (f"; {submitted} waiting for you" if submitted else "")))
    else:
        steps.append(Step(key="delivery", label="Photo upload and delivery", state="todo", detail="Needs an event"))
        steps.append(Step(key="proofing", label="Client proofing and approval", state="na", detail="Needs an event"))

    if invoices:
        paid = crmdocs.paid_map(db, [d.id for d in invoices])
        stats = [crmdocs.invoice_status(d, paid.get(d.id, 0)) for d in invoices]
        all_paid = all(s == "paid" for s in stats)
        if money_ok:
            balance = sum(d.total_minor - paid.get(d.id, 0) for d in invoices)
            detail = "All paid" if all_paid else f"{len(invoices)} invoice(s); {balance} still to pay (minor units)"
        else:
            detail = "All paid" if all_paid else "Payment outstanding"
        steps.append(Step(key="payment", label="Invoice and payment", state="done" if all_paid else "current", detail=detail))
    else:
        steps.append(Step(key="payment", label="Invoice and payment", state="todo", detail="No invoice issued yet"))

    current = next((s.key for s in steps if s.state in ("current", "todo")), None)
    return ProgressOut(steps=steps, current=current)


# =========================================================================================
# appointments and the calendar
# =========================================================================================
ApptKind = Literal["meeting", "consultation", "shoot", "other"]


class ApptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=320)
    kind: ApptKind = "meeting"
    starts_at: datetime
    ends_at: datetime
    tz: str = "UTC"
    contact_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = line(v, 160)
        if not v:
            raise ValueError("Give it a title")
        return v

    @field_validator("tz")
    @classmethod
    def _tz(cls, v: str) -> str:
        return _zone(v)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("Give the time with its time zone")
        return v


class ApptPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=320)
    kind: ApptKind | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    tz: str | None = None
    contact_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("tz")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return _zone(v) if v is not None else v


class ApptOut(BaseModel):
    id: uuid.UUID
    title: str
    kind: str
    starts_at: datetime
    ends_at: datetime
    tz: str
    contact_id: uuid.UUID | None
    job_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    location: str | None
    notes: str | None


def _appt_out(a: Appointment) -> ApptOut:
    return ApptOut(
        id=a.id, title=a.title, kind=a.kind, starts_at=a.starts_at, ends_at=a.ends_at, tz=a.tz,
        contact_id=a.contact_id, job_id=a.job_id, lead_id=a.lead_id, location=a.location, notes=a.notes,
    )


def _check_links(db, org_id, contact_id, job_id, lead_id) -> None:
    if contact_id and not db.scalar(select(Contact.id).where(Contact.id == contact_id, Contact.org_id == org_id)):
        raise invalid("Choose a client from this workspace")
    if job_id and not db.scalar(select(Job.id).where(Job.id == job_id, Job.org_id == org_id)):
        raise invalid("Choose a job from this workspace")
    if lead_id and not db.scalar(select(CrmLead.id).where(CrmLead.id == lead_id, CrmLead.org_id == org_id)):
        raise invalid("Choose a lead from this workspace")


@router.post("/appointments", response_model=ApptOut, status_code=status.HTTP_201_CREATED)
def create_appointment(org_id: uuid.UUID, body: ApptIn, user: CurrentUser, db: DbSession) -> ApptOut:
    gate(db, user, org_id, "crm.manage")
    if body.ends_at < body.starts_at:
        raise invalid("It cannot end before it starts")
    _check_links(db, org_id, body.contact_id, body.job_id, body.lead_id)
    a = Appointment(
        org_id=org_id, title=body.title, kind=body.kind, starts_at=body.starts_at, ends_at=body.ends_at,
        tz=body.tz, contact_id=body.contact_id, job_id=body.job_id, lead_id=body.lead_id,
        location=opt_line(body.location, 200), notes=opt_block(body.notes, 1000), created_by=user.id,
    )
    db.add(a)
    db.flush()
    log(db, user, org_id, "crm.appointment_create", "appointment", a.id, kind=a.kind)
    out = _appt_out(a)
    db.commit()
    return out


def _load_appt(db, org_id, appt_id) -> Appointment:
    a = db.scalar(select(Appointment).where(Appointment.id == appt_id, Appointment.org_id == org_id))
    if a is None:
        raise not_found("Appointment")
    return a


@router.patch("/appointments/{appt_id}", response_model=ApptOut)
def patch_appointment(
    org_id: uuid.UUID, appt_id: uuid.UUID, body: ApptPatch, user: CurrentUser, db: DbSession
) -> ApptOut:
    gate(db, user, org_id, "crm.manage")
    a = _load_appt(db, org_id, appt_id)
    ch = body.model_dump(exclude_unset=True)
    _check_links(db, org_id, ch.get("contact_id"), ch.get("job_id"), ch.get("lead_id"))
    for k, v in ch.items():
        if k == "title":
            v = line(v, 160) if v else None
            if not v:
                continue
        elif k == "location":
            v = opt_line(v, 200)
        elif k == "notes":
            v = opt_block(v, 1000)
        elif k in ("kind", "tz", "starts_at", "ends_at") and v is None:
            continue
        setattr(a, k, v)
    if a.ends_at < a.starts_at:
        raise invalid("It cannot end before it starts")
    log(db, user, org_id, "crm.appointment_update", "appointment", a.id)
    out = _appt_out(a)
    db.commit()
    return out


@router.delete("/appointments/{appt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_appointment(org_id: uuid.UUID, appt_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    a = _load_appt(db, org_id, appt_id)
    db.delete(a)
    log(db, user, org_id, "crm.appointment_delete", "appointment", appt_id)
    db.commit()


class CalItem(BaseModel):
    kind: Literal["appointment", "shoot", "delivery", "invoice_due", "follow_up"]
    title: str
    day: date  # the (first) day it falls on, at the studio's own calendar
    end_day: date | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    all_day: bool
    ref_type: Literal["appointment", "job", "invoice", "lead", "contact"]
    ref_id: uuid.UUID


MAX_RANGE_DAYS = 400


def _range(frm: date | None, to: date | None) -> tuple[date, date]:
    today = datetime.now(UTC).date()
    frm = frm or today.replace(day=1)
    to = to or frm + timedelta(days=41)
    if to < frm:
        raise invalid("The end is before the start")
    if (to - frm).days > MAX_RANGE_DAYS:
        raise invalid(f"At most {MAX_RANGE_DAYS} days at a time")
    return frm, to


def _calendar(db, org_id, frm: date, to: date, *, finance: bool) -> list[CalItem]:
    lo = datetime.combine(frm, datetime.min.time(), tzinfo=UTC) - timedelta(days=1)
    hi = datetime.combine(to, datetime.min.time(), tzinfo=UTC) + timedelta(days=2)
    items: list[CalItem] = []
    for a in db.scalars(select(Appointment).where(Appointment.org_id == org_id, Appointment.starts_at >= lo, Appointment.starts_at < hi)):
        z = ZoneInfo(a.tz)
        day = a.starts_at.astimezone(z).date()
        if frm <= day <= to:
            items.append(CalItem(kind="appointment", title=a.title, day=day, start_at=a.starts_at, end_at=a.ends_at,
                                 all_day=False, ref_type="appointment", ref_id=a.id))
    for j in db.scalars(
        select(Job).where(
            Job.org_id == org_id, Job.state != "cancelled", Job.shoot_start.is_not(None),
            Job.shoot_start <= to, func.coalesce(Job.shoot_end, Job.shoot_start) >= frm,
        )
    ):
        items.append(CalItem(kind="shoot", title=j.name, day=j.shoot_start, end_day=j.shoot_end or j.shoot_start,
                             all_day=True, ref_type="job", ref_id=j.id))
    for j in db.scalars(
        select(Job).where(Job.org_id == org_id, Job.state == "booked", Job.delivery_due.is_not(None), Job.delivery_due.between(frm, to))
    ):
        items.append(CalItem(kind="delivery", title=f"Deliver: {j.name}", day=j.delivery_due, all_day=True,
                             ref_type="job", ref_id=j.id))
    for n in db.scalars(
        select(CrmNote).where(CrmNote.org_id == org_id, CrmNote.kind == "follow_up", CrmNote.done_at.is_(None),
                              CrmNote.due_at >= lo, CrmNote.due_at < hi)
    ):
        day = n.due_at.date()
        if frm <= day <= to:
            ref_type, ref_id = ("lead", n.lead_id) if n.lead_id else (("contact", n.contact_id) if n.contact_id else ("job", n.job_id))
            items.append(CalItem(kind="follow_up", title=f"Follow up: {n.body[:60]}", day=day, start_at=n.due_at,
                                 all_day=False, ref_type=ref_type, ref_id=ref_id))
    if finance:
        invs = list(db.scalars(select(CrmDoc).where(CrmDoc.org_id == org_id, CrmDoc.kind == "invoice", CrmDoc.state == "issued", CrmDoc.due_on.between(frm, to))))
        paid = crmdocs.paid_map(db, [d.id for d in invs])
        for d in invs:
            if crmdocs.invoice_status(d, paid.get(d.id, 0)) != "paid":
                items.append(CalItem(kind="invoice_due", title=f"Invoice {d.number} due", day=d.due_on, all_day=True,
                                     ref_type="invoice", ref_id=d.id))
    items.sort(key=lambda i: (i.day, i.start_at or datetime.min.replace(tzinfo=UTC), i.title))
    return items


@router.get("/calendar", response_model=list[CalItem])
def calendar(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> list[CalItem]:
    m = gate(db, user, org_id, "crm.view")
    a, b = _range(frm, to)
    return _calendar(db, org_id, a, b, finance=holds(m, "finance.view"))


def build_ics(items: list[CalItem], *, now: datetime, name: str = "EventLens") -> bytes:
    fmt = "%Y%m%dT%H%M%SZ"
    props = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//EventLens//Studio CRM//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_esc(line(name, 80))}", "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    for i in items:
        props += ["BEGIN:VEVENT", f"UID:crm-{i.kind}-{i.ref_id}-{i.day.isoformat()}@eventlens", f"DTSTAMP:{now.strftime(fmt)}"]
        if i.all_day:
            end = (i.end_day or i.day) + timedelta(days=1)
            props += [f"DTSTART;VALUE=DATE:{i.day.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}"]
        else:
            s = i.start_at.astimezone(UTC)
            e = (i.end_at or i.start_at + timedelta(minutes=30)).astimezone(UTC)
            props += [f"DTSTART:{s.strftime(fmt)}", f"DTEND:{e.strftime(fmt)}"]
        props += [f"SUMMARY:{_esc(line(i.title, 120))}", "END:VEVENT"]
    props.append("END:VCALENDAR")
    return ("\r\n".join(x for p in props for x in _fold(p)) + "\r\n").encode("utf-8")


# ---- the subscription address (22.7) -----------------------------------------------------------------
FEED_PAST_DAYS, FEED_AHEAD_DAYS = 30, 366


def feed_token(org_id: uuid.UUID, version: int) -> str:
    return mailtokens.sign("feed", org_id, str(version))


def feed_items(db, org_id: uuid.UUID, *, invoices: bool) -> list[CalItem]:
    today = datetime.now(UTC).date()
    return _calendar(db, org_id, today - timedelta(days=FEED_PAST_DAYS), today + timedelta(days=FEED_AHEAD_DAYS), finance=invoices)


class FeedOut(BaseModel):
    enabled: bool
    invoices: bool
    path: str | None  # the address a calendar app subscribes to; only staff who manage the CRM see it


class FeedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    invoices: bool = False  # invoice due dates ("Invoice INV-0003 due", never an amount); needs finance access


def _feed_out(s) -> FeedOut:
    return FeedOut(enabled=s.feed_enabled, invoices=s.feed_invoices,
                   path=f"/api/studio-feed/{feed_token(s.org_id, s.feed_version)}.ics" if s.feed_enabled else None)


@router.get("/calendar-feed", response_model=FeedOut)
def get_feed(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> FeedOut:
    gate(db, user, org_id, "crm.manage")
    return _feed_out(settings_of(db, org_id))


@router.put("/calendar-feed", response_model=FeedOut)
def put_feed(org_id: uuid.UUID, body: FeedIn, user: CurrentUser, db: DbSession) -> FeedOut:
    """Switch the subscription address on or off. Anyone holding the address can read the calendar (no
    login), so it is only for the owner's own calendar apps; "Replace" below ends every copy of it."""
    m = gate(db, user, org_id, "crm.manage")
    if body.invoices and not holds(m, "finance.view"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    s = settings_of(db, org_id, lock=True)
    s.feed_enabled, s.feed_invoices = body.enabled, body.enabled and body.invoices
    log(db, user, org_id, "crm.calendar_feed", "organization", org_id, enabled=s.feed_enabled, invoices=s.feed_invoices)
    out = _feed_out(s)
    db.commit()
    return out


@router.post("/calendar-feed/replace", response_model=FeedOut)
def replace_feed(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> FeedOut:
    gate(db, user, org_id, "crm.manage")
    s = settings_of(db, org_id, lock=True)
    s.feed_version += 1
    log(db, user, org_id, "crm.calendar_feed_replace", "organization", org_id)
    out = _feed_out(s)
    db.commit()
    return out


@router.get("/calendar.ics")
def calendar_ics(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> Response:
    """The studio's calendar as a file to open in any calendar app: built now, never stored. It holds
    appointments, shoots, deliveries and follow-ups (no money)."""
    gate(db, user, org_id, "crm.view")
    enforce(db, "crm.export", str(user.id))
    a, b = _range(frm, to)
    items = _calendar(db, org_id, a, b, finance=False)
    body = build_ics(items, now=datetime.now(UTC))
    log(db, user, org_id, "crm.calendar_export", "organization", org_id, items=len(items))
    db.commit()
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="studio-calendar.ics"'})


@router.get("/appointments", response_model=list[ApptOut])
def list_appointments(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> list[ApptOut]:
    gate(db, user, org_id, "crm.view")
    a, b = _range(frm, to)
    lo = datetime.combine(a, datetime.min.time(), tzinfo=UTC) - timedelta(days=1)
    hi = datetime.combine(b, datetime.min.time(), tzinfo=UTC) + timedelta(days=2)
    rows = db.scalars(select(Appointment).where(Appointment.org_id == org_id, Appointment.starts_at >= lo, Appointment.starts_at < hi).order_by(Appointment.starts_at))
    return [_appt_out(x) for x in rows]


# =========================================================================================
# equipment
# =========================================================================================
EquipCategory = Literal["camera", "lens", "light", "audio", "drone", "storage", "support", "other"]
EquipStatus = Literal["available", "in_repair", "retired"]


class EquipIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=240)
    category: EquipCategory = "camera"
    make_model: str | None = Field(default=None, max_length=120)
    serial: str | None = Field(default=None, max_length=80)
    purchased_on: date | None = None
    cost_minor: int | None = Field(default=None, ge=0, le=10**12)
    status: EquipStatus = "available"
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 120)
        if not v:
            raise ValueError("Give it a name")
        return v


class EquipPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=240)
    category: EquipCategory | None = None
    make_model: str | None = Field(default=None, max_length=120)
    serial: str | None = Field(default=None, max_length=80)
    purchased_on: date | None = None
    cost_minor: int | None = Field(default=None, ge=0, le=10**12)
    status: EquipStatus | None = None
    notes: str | None = Field(default=None, max_length=1000)


class EquipOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str
    make_model: str | None
    serial: str | None
    purchased_on: date | None
    cost_minor: int | None
    status: str
    notes: str | None


class BookingOut(BaseModel):
    id: uuid.UUID
    equipment_id: uuid.UUID
    equipment_name: str
    job_id: uuid.UUID
    job_name: str
    date_from: date
    date_to: date


def _equip_out(e: Equipment, *, cost: bool) -> EquipOut:
    return EquipOut(
        id=e.id, name=e.name, category=e.category, make_model=e.make_model, serial=e.serial,
        purchased_on=e.purchased_on, cost_minor=e.cost_minor if cost else None, status=e.status, notes=e.notes,
    )


def _load_equip(db, org_id, equipment_id, *, lock=False) -> Equipment:
    q = select(Equipment).where(Equipment.id == equipment_id, Equipment.org_id == org_id)
    if lock:
        q = q.with_for_update()
    e = db.scalar(q)
    if e is None:
        raise not_found("Equipment")
    return e


@router.get("/equipment", response_model=list[EquipOut])
def list_equipment(org_id: uuid.UUID, user: CurrentUser, db: DbSession, status_: Annotated[EquipStatus | None, Query(alias="status")] = None) -> list[EquipOut]:
    m = gate(db, user, org_id, "crm.view")
    stmt = select(Equipment).where(Equipment.org_id == org_id)
    if status_:
        stmt = stmt.where(Equipment.status == status_)
    cost = holds(m, "finance.view")
    return [_equip_out(e, cost=cost) for e in db.scalars(stmt.order_by(Equipment.category, func.lower(Equipment.name)))]


@router.post("/equipment", response_model=EquipOut, status_code=status.HTTP_201_CREATED)
def create_equipment(org_id: uuid.UUID, body: EquipIn, user: CurrentUser, db: DbSession) -> EquipOut:
    m = gate(db, user, org_id, "crm.manage")
    if body.cost_minor is not None and not holds(m, "finance.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    e = Equipment(
        org_id=org_id, name=body.name, category=body.category, make_model=opt_line(body.make_model, 120),
        serial=opt_line(body.serial, 80), purchased_on=body.purchased_on, cost_minor=body.cost_minor,
        status=body.status, notes=opt_block(body.notes, 1000),
    )
    db.add(e)
    db.flush()
    log(db, user, org_id, "crm.equipment_create", "equipment", e.id, category=e.category)
    out = _equip_out(e, cost=holds(m, "finance.view"))
    db.commit()
    return out


@router.patch("/equipment/{equipment_id}", response_model=EquipOut)
def patch_equipment(
    org_id: uuid.UUID, equipment_id: uuid.UUID, body: EquipPatch, user: CurrentUser, db: DbSession
) -> EquipOut:
    m = gate(db, user, org_id, "crm.manage")
    e = _load_equip(db, org_id, equipment_id)
    ch = body.model_dump(exclude_unset=True)
    if "cost_minor" in ch and not holds(m, "finance.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    for k, v in ch.items():
        if k in ("make_model", "serial"):
            v = opt_line(v, 120)
        elif k == "notes":
            v = opt_block(v, 1000)
        elif k in ("name", "category", "status") and v is None:
            continue
        setattr(e, k, v)
    log(db, user, org_id, "crm.equipment_update", "equipment", e.id, fields=sorted(ch))
    out = _equip_out(e, cost=holds(m, "finance.view"))
    db.commit()
    return out


@router.delete("/equipment/{equipment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_equipment(org_id: uuid.UUID, equipment_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    e = _load_equip(db, org_id, equipment_id)
    db.delete(e)  # its bookings go with it
    log(db, user, org_id, "crm.equipment_delete", "equipment", equipment_id)
    db.commit()


class BookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equipment_id: uuid.UUID
    date_from: date | None = None
    date_to: date | None = None


def _bookings_out(db, rows: list[EquipmentBooking]) -> list[BookingOut]:
    if not rows:
        return []
    en = dict(db.execute(select(Equipment.id, Equipment.name).where(Equipment.id.in_({r.equipment_id for r in rows}))).all())
    jn = dict(db.execute(select(Job.id, Job.name).where(Job.id.in_({r.job_id for r in rows}))).all())
    return [
        BookingOut(id=r.id, equipment_id=r.equipment_id, equipment_name=en.get(r.equipment_id, ""),
                   job_id=r.job_id, job_name=jn.get(r.job_id, ""), date_from=r.date_from, date_to=r.date_to)
        for r in rows
    ]


@router.get("/jobs/{job_id}/equipment", response_model=list[BookingOut])
def job_equipment(org_id: uuid.UUID, job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[BookingOut]:
    gate(db, user, org_id, "crm.view")
    j = load_job(db, org_id, job_id)
    return _bookings_out(db, list(db.scalars(select(EquipmentBooking).where(EquipmentBooking.job_id == j.id).order_by(EquipmentBooking.date_from))))


@router.post("/jobs/{job_id}/equipment", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def book_equipment(
    org_id: uuid.UUID, job_id: uuid.UUID, body: BookIn, user: CurrentUser, db: DbSession
) -> BookingOut:
    gate(db, user, org_id, "crm.manage")
    j = load_job(db, org_id, job_id)
    start = body.date_from or j.shoot_start
    end = body.date_to or j.shoot_end or start
    if start is None or end is None:
        raise invalid("Give the dates, or set the job's shoot dates first")
    if end < start:
        raise invalid("The booking cannot end before it starts")
    e = _load_equip(db, org_id, body.equipment_id, lock=True)  # the lock makes the overlap check safe
    if e.status != "available":
        raise conflict(f"{e.name} is {e.status.replace('_', ' ')}")
    clash = db.execute(
        select(Job.name)
        .join(EquipmentBooking, EquipmentBooking.job_id == Job.id)
        .where(EquipmentBooking.equipment_id == e.id, EquipmentBooking.date_from <= end, EquipmentBooking.date_to >= start)
        .limit(1)
    ).first()
    if clash:
        raise conflict(f"{e.name} is already booked for “{clash[0]}” on those dates")
    b = EquipmentBooking(org_id=org_id, equipment_id=e.id, job_id=j.id, date_from=start, date_to=end)
    db.add(b)
    db.flush()
    log(db, user, org_id, "crm.equipment_book", "equipment", e.id, job_id=str(j.id))
    out = _bookings_out(db, [b])[0]
    db.commit()
    return out


@router.delete("/equipment-bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def unbook_equipment(org_id: uuid.UUID, booking_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    b = db.scalar(select(EquipmentBooking).where(EquipmentBooking.id == booking_id, EquipmentBooking.org_id == org_id))
    if b is None:
        raise not_found("Booking")
    db.delete(b)
    log(db, user, org_id, "crm.equipment_unbook", "equipment", b.equipment_id)
    db.commit()


@router.get("/equipment/{equipment_id}/bookings", response_model=list[BookingOut])
def equipment_bookings(org_id: uuid.UUID, equipment_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[BookingOut]:
    gate(db, user, org_id, "crm.view")
    e = _load_equip(db, org_id, equipment_id)
    return _bookings_out(db, list(db.scalars(select(EquipmentBooking).where(EquipmentBooking.equipment_id == e.id).order_by(EquipmentBooking.date_from.desc()).limit(100))))

