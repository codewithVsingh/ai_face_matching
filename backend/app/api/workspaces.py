"""Workspaces (studios): list/create/switch data, studio profile, brand, onboarding, team and
invitations (Phase 8). Every route is authorised from the caller's membership; a workspace the
caller does not belong to answers 404, a missing capability inside one's own workspace answers 403.
"""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator
from sqlalchemy import func, select

from app import permissions, team
from app.audit import audit
from app.billing import entitlements
from app.billing import service as billing_service
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_membership
from app.models import Membership, Organization, User, WorkspaceInvitation, WorkspaceNameHistory
from app.ratelimit import client_ip, enforce

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])
public_router = APIRouter(prefix="/api/invitations", tags=["invitations"])

BUSINESS_TYPES = ("individual", "studio", "event_organizer", "agency", "other")
INTERESTS = (
    "weddings",
    "portraits",
    "events",
    "corporate",
    "family",
    "newborn",
    "sports",
    "fashion",
    "travel",
    "product",
)
MODULES = (
    "photo_drive",
    "ai_delivery",
    "qr_studio",
    "galleries",
    "proofing",
    "invitations",
    "analytics",
    "crm",
    "portfolio",
)
SOCIAL_KEYS = ("instagram", "facebook", "youtube", "x", "linkedin", "tiktok", "pinterest")
MAX_OWNED_WORKSPACES = 10
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_PHONE = re.compile(r"^[0-9+()\-.\s]{5,25}$")
LOGO_FORMATS = {"PNG", "JPEG", "WEBP"}
LOGO_MAX_EDGE = 512

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


# ---- shapes ------------------------------------------------------------------------------------
class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    role_label: str
    capabilities: list[str]
    onboarding_status: str
    business_type: str | None
    description: str | None
    contact_email: str | None
    contact_phone: str | None
    website: str | None
    location: str | None
    social_links: dict[str, str]
    guest_hidden: list[str] = []
    brand_color: str | None
    timezone: str | None
    interests: list[str]
    preferred_modules: list[str]
    logo_url: str | None
    completeness: int  # percent of the profile that is filled in
    missing: list[str]
    member_count: int
    created_at: datetime
    deletion_due_at: datetime | None = None


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    business_type: Literal["individual", "studio", "event_organizer", "agency", "other"] | None = (
        None
    )


def _blank(v: str | None) -> str | None:
    v = (v or "").strip()
    return v or None


class ProfilePatch(BaseModel):
    """Every field is optional; send only what changes. An empty string clears a field."""

    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    business_type: Literal["individual", "studio", "event_organizer", "agency", "other"] | None = (
        None
    )
    description: str | None = Field(default=None, max_length=600)
    contact_email: EmailStr | Literal[""] | None = None
    contact_phone: str | None = Field(default=None, max_length=25)
    website: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=120)
    social_links: dict[str, str] | None = None
    guest_hidden: list[str] | None = None
    brand_color: str | None = None
    timezone: str | None = None
    interests: list[str] | None = None
    preferred_modules: list[str] | None = None

    @field_validator("guest_hidden")
    @classmethod
    def _hidden(cls, v):
        if v is None:
            return v
        for item in v:
            if item != "website" and not re.fullmatch(r"social:[a-z0-9_]{1,30}", item):
                raise ValueError("Unknown studio detail")
        return sorted(set(v))

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v):
        v = _blank(v)
        if v and not _PHONE.match(v):
            raise ValueError("Enter a phone number with digits, spaces, + ( ) - only")
        return v or ""

    @field_validator("website")
    @classmethod
    def _site(cls, v):
        return _clean_url(v, "website")

    @field_validator("brand_color")
    @classmethod
    def _color(cls, v):
        v = _blank(v)
        if v and not _COLOR.match(v):
            raise ValueError("Use a colour like #263ee8")
        return v.lower() if v else ""

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        v = _blank(v)
        if v:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                raise ValueError("Unknown time zone") from None
        return v or ""

    @field_validator("social_links")
    @classmethod
    def _social(cls, v):
        if v is None:
            return v
        out = {}
        for k, url in v.items():
            if k not in SOCIAL_KEYS:
                raise ValueError(f"Unsupported social link: {k}")
            clean = _clean_url(url, k)
            if clean:
                out[k] = clean
        return out

    @field_validator("interests")
    @classmethod
    def _interests(cls, v):
        return _choose(v, INTERESTS, "interest")

    @field_validator("preferred_modules")
    @classmethod
    def _modules(cls, v):
        return _choose(v, MODULES, "module")


def _choose(v, allowed, what):
    if v is None:
        return v
    bad = [x for x in v if x not in allowed]
    if bad:
        raise ValueError(f"Unknown {what}: {bad[0]}")
    return list(dict.fromkeys(v))[:12]


_HOST = re.compile(r"^(localhost|([A-Za-z0-9-]+\.)+[A-Za-z]{2,})$")


def _clean_url(v: str | None, label: str) -> str | None:
    v = _blank(v)
    if v is None:
        return ""
    if "://" not in v:
        v = f"https://{v}"
    p = urlparse(v)
    try:
        ok = (
            p.scheme in ("http", "https")
            and " " not in v
            and len(v) <= 200
            and bool(p.hostname and _HOST.match(p.hostname))
            and (p.port is None or p.port > 0)
            and not p.username
        )
    except ValueError:  # an unparsable port, e.g. "javascript:alert(1)" read as host:port
        ok = False
    if not ok:
        raise ValueError(f"Enter a valid web address for {label}")
    return v


class OnboardingIn(ProfilePatch):
    status: Literal["completed", "skipped"] = "completed"


# ---- helpers -----------------------------------------------------------------------------------
_PROFILE_FIELDS = (
    ("logo", "Logo"),
    ("description", "Business description"),
    ("contact_email", "Contact e-mail"),
    ("contact_phone", "Contact number"),
    ("website", "Website"),
    ("location", "Location"),
    ("brand_color", "Brand colour"),
    ("business_type", "Business type"),
)


def _completeness(org: Organization) -> tuple[int, list[str]]:
    missing = []
    for key, label in _PROFILE_FIELDS:
        filled = org.logo_sha256 if key == "logo" else getattr(org, key)
        if not filled:
            missing.append(label)
    done = len(_PROFILE_FIELDS) - len(missing)
    return round(100 * done / len(_PROFILE_FIELDS)), missing


def logo_url(org: Organization) -> str | None:
    return f"/api/workspaces/{org.id}/logo?v={org.logo_sha256[:12]}" if org.logo_sha256 else None


def workspace_out(
    db, org: Organization, role: str, granted: list[str] | None = None
) -> WorkspaceOut:
    pct, missing = _completeness(org)
    return WorkspaceOut(
        id=org.id,
        name=org.name,
        role=role,
        role_label=permissions.ROLE_LABELS[role],
        capabilities=permissions.capabilities_of(role, granted),
        onboarding_status=org.onboarding_status,
        business_type=org.business_type,
        description=org.description,
        contact_email=org.contact_email,
        contact_phone=org.contact_phone,
        website=org.website,
        location=org.location,
        social_links=org.social_links or {},
        guest_hidden=list(org.guest_hidden or []),
        brand_color=org.brand_color,
        timezone=(org.settings or {}).get("timezone"),
        interests=list(org.interests or []),
        preferred_modules=list(org.preferred_modules or []),
        logo_url=logo_url(org),
        completeness=pct,
        missing=missing,
        member_count=team.member_count(db, org.id),
        created_at=org.created_at,
        deletion_due_at=org.deletion_due_at,
    )


def _need(m: Membership, capability: str) -> None:
    if not permissions.has_perm(m.role, m.permissions, capability):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")


def _ctx(db, user, org_id: uuid.UUID) -> tuple[Organization, Membership]:
    m = load_membership(db, user, org_id)
    return db.get(Organization, org_id), m


def _apply_profile(org: Organization, body: ProfilePatch) -> list[str]:
    changes = body.model_dump(exclude_unset=True)
    for key in (
        "name",
        "business_type",
        "description",
        "contact_phone",
        "website",
        "location",
        "brand_color",
    ):
        if key in changes:
            setattr(org, key, _blank(changes[key]) if key != "name" else changes[key])
    if "contact_email" in changes:
        org.contact_email = _blank(changes["contact_email"])
    if "social_links" in changes:
        org.social_links = changes["social_links"] or {}
    if "guest_hidden" in changes:
        org.guest_hidden = changes["guest_hidden"] or []
    if "timezone" in changes:
        settings = dict(org.settings or {})
        if changes["timezone"]:
            settings["timezone"] = changes["timezone"]
        else:
            settings.pop("timezone", None)
        org.settings = settings
    if "interests" in changes:
        org.interests = changes["interests"] or []
    if "preferred_modules" in changes:
        org.preferred_modules = changes["preferred_modules"] or []
    return sorted(changes)


# ---- list / create / read / update --------------------------------------------------------------
@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(user: CurrentUser, db: DbSession) -> list[WorkspaceOut]:
    rows = db.execute(
        select(Organization, Membership)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at, Organization.name)
    ).all()
    return [workspace_out(db, o, m.role, m.permissions) for o, m in rows]


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(body: WorkspaceCreate, user: CurrentUser, db: DbSession) -> WorkspaceOut:
    if not permissions.can_create_workspace(user.account_type):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Creating additional workspaces is available on Photography Studio and Event Organiser plans. Upgrade your subscription or contact your administrator.",
        )
    enforce(db, "workspace.create", f"user:{user.id}")
    owned = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.user_id == user.id, Membership.role == "owner")
    )
    if (owned or 0) >= MAX_OWNED_WORKSPACES:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"You can own up to {MAX_OWNED_WORKSPACES} workspaces."
        )
    billing_service.check_free_workspaces(db, user.id)
    org = Organization(
        id=uuid.uuid4(),
        name=body.name,
        business_type=body.business_type,
        onboarding_status="pending",
    )
    db.add(org)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
    billing_service.start_workspace_plan(db, org)  # Phase 22: a new workspace starts on Pinhole
    audit(
        db,
        "workspace.create",
        org_id=org.id,
        actor=user.id,
        object_type="workspace",
        object_id=org.id,
    )
    db.commit()
    return workspace_out(db, org, "owner")


@router.get("/{org_id}", response_model=WorkspaceOut)
def get_workspace(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> WorkspaceOut:
    org, m = _ctx(db, user, org_id)
    return workspace_out(db, org, m.role, m.permissions)


@router.get("/{org_id}/permissions")
def permission_matrix(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    """The role/capability table and granular permission catalog, for the team screen."""
    _org, m = _ctx(db, user, org_id)
    role = m.role
    return {
        "you": role,
        "can_edit_permissions": role == "owner",
        "roles": [
            {
                "role": r,
                "label": permissions.ROLE_LABELS[r],
                "summary": permissions.ROLE_SUMMARY[r],
                "capabilities": permissions.capabilities_of(r),
            }
            for r in permissions.ROLES
        ],
        "assignable_by_you": list(permissions.ASSIGNABLE.get(role, ())),
        "groups": permissions.PERMISSION_GROUPS,
        "strict_owner_only": sorted(permissions.STRICT_OWNER_PERMISSIONS),
    }


@router.patch("/{org_id}", response_model=WorkspaceOut)
def update_workspace(
    org_id: uuid.UUID, body: ProfilePatch, user: CurrentUser, db: DbSession
) -> WorkspaceOut:
    org, m = _ctx(db, user, org_id)
    _need(m, "workspace.manage")
    before = org.name
    fields = _apply_profile(org, body)
    if org.name != before:
        db.add(WorkspaceNameHistory(org_id=org.id, old_name=before, new_name=org.name, changed_by=user.id))
    audit(
        db,
        "workspace.update",
        org_id=org.id,
        actor=user.id,
        object_type="workspace",
        object_id=org.id,
        fields=fields,
    )
    db.commit()
    return workspace_out(db, org, m.role, m.permissions)


class NameChange(BaseModel):
    old_name: str
    new_name: str
    changed_at: datetime
    changed_by: str | None


@router.get("/{org_id}/name-history", response_model=list[NameChange])
def name_history(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[NameChange]:
    """Every earlier name of the workspace, newest first (22.7)."""
    _org, m = _ctx(db, user, org_id)
    _need(m, "workspace.manage")
    rows = db.execute(
        select(WorkspaceNameHistory, User.display_name)
        .outerjoin(User, User.id == WorkspaceNameHistory.changed_by)
        .where(WorkspaceNameHistory.org_id == org_id)
        .order_by(WorkspaceNameHistory.changed_at.desc())
        .limit(100)
    ).all()
    return [NameChange(old_name=h.old_name, new_name=h.new_name, changed_at=h.changed_at, changed_by=n) for h, n in rows]


@router.post("/{org_id}/onboarding", response_model=WorkspaceOut)
def finish_onboarding(
    org_id: uuid.UUID, body: OnboardingIn, user: CurrentUser, db: DbSession
) -> WorkspaceOut:
    """Save whatever the onboarding screens collected and mark them completed or skipped. Both are
    final for the screens (they are not shown again); everything stays editable in settings."""
    org, m = _ctx(db, user, org_id)
    _need(m, "workspace.manage")
    fields = [f for f in _apply_profile(org, body) if f != "status"]
    org.onboarding_status = body.status
    audit(
        db,
        f"workspace.onboarding_{body.status}",
        org_id=org.id,
        actor=user.id,
        object_type="workspace",
        object_id=org.id,
        fields=fields,
    )
    db.commit()
    return workspace_out(db, org, m.role, m.permissions)


# ---- logo -----------------------------------------------------------------------------------------
@router.put("/{org_id}/logo", response_model=WorkspaceOut)
async def put_logo(
    org_id: uuid.UUID, user: CurrentUser, db: DbSession, file: Annotated[UploadFile, File()]
) -> WorkspaceOut:
    org, m = _ctx(db, user, org_id)
    _need(m, "workspace.manage")
    entitlements.require_feature(db, org, "logo")
    enforce(db, "workspace.logo", f"user:{user.id}")
    limit = get_settings().logo_max_bytes
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"The logo must be under {limit // 1024 // 1024} MB."
        )
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in LOGO_FORMATS or getattr(im, "n_frames", 1) != 1:
                raise ValueError("format")
            if im.width * im.height > get_settings().max_decoded_pixels:
                raise ValueError("size")
            im = ImageOps.exif_transpose(im).convert("RGBA")
            im.thumbnail((LOGO_MAX_EDGE, LOGO_MAX_EDGE))
            out = io.BytesIO()
            im.save(out, "PNG", optimize=True)  # re-encoded: no metadata, no embedded surprises
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload a PNG, JPEG or WebP image for the logo."
        ) from None
    data = out.getvalue()
    org.logo_data = data
    org.logo_content_type = "image/png"
    org.logo_sha256 = hashlib.sha256(data).hexdigest()
    org.logo_updated_at = datetime.now(UTC)
    audit(
        db,
        "workspace.logo_set",
        org_id=org.id,
        actor=user.id,
        object_type="workspace",
        object_id=org.id,
    )
    db.commit()
    return workspace_out(db, org, m.role, m.permissions)


@router.delete("/{org_id}/logo", response_model=WorkspaceOut)
def delete_logo(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> WorkspaceOut:
    org, m = _ctx(db, user, org_id)
    _need(m, "workspace.manage")
    org.logo_data = org.logo_content_type = org.logo_sha256 = org.logo_updated_at = None
    audit(
        db,
        "workspace.logo_removed",
        org_id=org.id,
        actor=user.id,
        object_type="workspace",
        object_id=org.id,
    )
    db.commit()
    return workspace_out(db, org, m.role, m.permissions)


@router.get("/{org_id}/logo")
def get_logo(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    org, _m = _ctx(db, user, org_id)
    if not org.logo_data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo")
    return Response(
        org.logo_data,
        media_type=org.logo_content_type or "image/png",
        headers={
            "Cache-Control": "private, max-age=3600",
            "ETag": f'"{org.logo_sha256}"',
            "Content-Disposition": "inline",
        },
    )


# ---- team --------------------------------------------------------------------------------------
class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    role_label: str
    joined_at: datetime
    is_you: bool
    you_can_manage: bool
    permissions: list[str] = []
    effective_permissions: list[str] = []


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    role_label: str
    permissions: list[str] = []
    created_at: datetime
    expires_at: datetime
    expired: bool
    invited_by: str | None


class InvitationCreated(InvitationOut):
    token: str  # shown once; only its hash is stored
    accept_path: str
    delivery: Literal["link"] = "link"  # the link is always shown to the inviter as well
    # what happened to the e-mail copy; "not_configured" = this installation cannot send e-mail yet
    email_delivery: Literal[
        "queued", "not_configured", "limit_reached", "invalid_address", "duplicate"
    ] = "not_configured"


class InviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    role: Literal["owner", "admin", "photographer", "collaborator", "organizer"]
    permissions: list[str] = Field(default_factory=list, max_length=60)


class RoleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["owner", "admin", "photographer", "collaborator", "organizer"]


class PermissionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permissions: list[str] = Field(default_factory=list, max_length=60)


def _member_out(m: Membership, u: User, actor_role: str, actor_id: uuid.UUID) -> MemberOut:
    granted = (
        sorted(permissions.GRANTABLE_PERMISSIONS)
        if m.role == "owner"
        else permissions.normalize_grants(m.permissions)
    )
    return MemberOut(
        user_id=u.id,
        email=u.email,
        display_name=u.display_name,
        role=m.role,
        role_label=permissions.ROLE_LABELS[m.role],
        joined_at=m.created_at,
        is_you=u.id == actor_id,
        you_can_manage=u.id != actor_id and permissions.may_manage(actor_role, m.role),
        permissions=granted,
        effective_permissions=sorted(permissions.resolve_member_permissions(m.role, m.permissions)),
    )


def _invitation_out(inv: WorkspaceInvitation, inviter: str | None) -> InvitationOut:
    return InvitationOut(
        id=inv.id,
        email=inv.email,
        role=inv.role,
        role_label=permissions.ROLE_LABELS[inv.role],
        permissions=permissions.normalize_grants(inv.permissions),
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        expired=inv.expires_at <= datetime.now(UTC),
        invited_by=inviter,
    )


@router.get("/{org_id}/members", response_model=list[MemberOut])
def list_members(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[MemberOut]:
    _org, actor_m = _ctx(db, user, org_id)
    _need(actor_m, "team.view")
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == org_id)
        .order_by(Membership.created_at, User.display_name)
    ).all()
    return [_member_out(m, u, actor_m.role, user.id) for m, u in rows]


@router.patch("/{org_id}/members/{member_id}", response_model=MemberOut)
def change_member_role(
    org_id: uuid.UUID, member_id: uuid.UUID, body: RoleIn, user: CurrentUser, db: DbSession
) -> MemberOut:
    _org, actor_m = _ctx(db, user, org_id)
    _need(actor_m, "team.manage")
    m = team.change_role(db, org_id, user, actor_m.role, member_id, body.role)
    db.commit()
    u = db.get(User, member_id)
    return _member_out(m, u, actor_m.role, user.id)


@router.patch("/{org_id}/members/{member_id}/permissions", response_model=MemberOut)
def update_member_permissions(
    org_id: uuid.UUID, member_id: uuid.UUID, body: PermissionsIn, user: CurrentUser, db: DbSession
) -> MemberOut:
    """Only a Studio Owner can grant or revoke granular feature permissions for a member."""
    _org, actor_m = _ctx(db, user, org_id)
    _need(actor_m, "team.permissions")
    m = team.set_member_permissions(db, org_id, user, actor_m.role, member_id, body.permissions)
    db.commit()
    u = db.get(User, member_id)
    return _member_out(m, u, actor_m.role, user.id)


@router.delete("/{org_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    org_id: uuid.UUID, member_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    """Remove a member, or leave the workspace yourself (any role; the last owner cannot)."""
    _org, actor_m = _ctx(db, user, org_id)
    if member_id != user.id:
        _need(actor_m, "team.manage")
    team.remove_member(db, org_id, user, actor_m.role, member_id)
    db.commit()


@router.get("/{org_id}/invitations", response_model=list[InvitationOut])
def list_invitations(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[InvitationOut]:
    _org, actor_m = _ctx(db, user, org_id)
    _need(actor_m, "team.view")
    rows = db.execute(
        select(WorkspaceInvitation, User.display_name)
        .outerjoin(User, User.id == WorkspaceInvitation.invited_by)
        .where(
            WorkspaceInvitation.org_id == org_id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
        .order_by(WorkspaceInvitation.created_at.desc())
    ).all()
    return [_invitation_out(i, who) for i, who in rows]


@router.post(
    "/{org_id}/invitations", response_model=InvitationCreated, status_code=status.HTTP_201_CREATED
)
def create_invitation(
    org_id: uuid.UUID, body: InviteIn, user: CurrentUser, db: DbSession
) -> InvitationCreated:
    _org, actor_m = _ctx(db, user, org_id)
    _need(actor_m, "team.manage")
    enforce(db, "team.invite", f"user:{user.id}")
    created = team.invite(
        db, org_id, user, actor_m.role, str(body.email), body.role, body.permissions
    )
    db.commit()
    out = _invitation_out(created.invitation, user.display_name)
    return InvitationCreated(
        **out.model_dump(),
        token=created.token,
        accept_path=f"/invite/{created.token}",
        email_delivery=created.email,  # type: ignore[arg-type]
    )


@router.delete("/{org_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    org_id: uuid.UUID, invitation_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    _org, actor_m = _ctx(db, user, org_id)
    _need(actor_m, "team.manage")
    team.revoke_invitation(db, org_id, user, actor_m.role, invitation_id)
    db.commit()


# ---- invitation link (public preview, authenticated accept) -------------------------------------
class InvitationPreview(BaseModel):
    workspace_name: str
    role: str
    role_label: str
    email_hint: str
    expires_at: datetime
    account_exists: bool


def _mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}{'*' * max(len(name) - 1, 2)}@{domain}"


@public_router.get("/{token}", response_model=InvitationPreview)
def preview_invitation(token: str, request: Request, db: DbSession) -> InvitationPreview:
    enforce(db, "invitation.preview", client_ip(request))
    inv = team.find_invitation(db, token)
    team.check_usable(inv)
    org = db.get(Organization, inv.org_id)
    exists = db.scalar(select(User.id).where(User.email == inv.email)) is not None
    return InvitationPreview(
        workspace_name=org.name,
        role=inv.role,
        role_label=permissions.ROLE_LABELS[inv.role],
        email_hint=_mask(inv.email),
        expires_at=inv.expires_at,
        account_exists=exists,
    )


@public_router.post("/{token}/accept", response_model=WorkspaceOut)
def accept_invitation(token: str, user: CurrentUser, db: DbSession) -> WorkspaceOut:
    enforce(db, "invitation.accept", f"user:{user.id}")
    inv = team.find_invitation(db, token, lock=True)  # row lock: two clicks cannot both succeed
    org = team.accept(db, inv, user)
    db.commit()
    m = load_membership(db, user, org.id)
    return workspace_out(db, org, m.role, m.permissions)
