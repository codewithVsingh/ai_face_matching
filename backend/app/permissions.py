"""Workspace roles, account-type workspace creation gate, and granular per-member permissions.

Owner-first security model:
  * Only `studio` (Photography studio) and `organizer` (Event organiser) accounts may create
    additional workspaces (`can_create_workspace`). `photographer` (Individual photographer) and
    invited-only accounts cannot create extra workspaces.
  * Inside a workspace, `owner` has full control. All non-owner roles (`admin`, `photographer`,
    `collaborator`, `organizer`) start with safe view-only baseline permissions; major features are
    Owner-only by default unless a `Studio owner` explicitly grants specific permissions to that
    member.
  * Permanent deletion (`workspace.delete_data`, `event.delete`) and editing member permissions
    (`team.permissions`) are STRICTLY Owner-only and can never be granted to any team member.
"""

from __future__ import annotations

from collections.abc import Iterable

ROLES = ("owner", "admin", "photographer", "collaborator", "organizer")
ROLE_LABELS = {
    "owner": "Studio owner",
    "admin": "Studio admin",
    "photographer": "Photographer",
    "collaborator": "Collaborator",
    "organizer": "Event organizer",
}
ROLE_SUMMARY = {
    "owner": "Full control of the workspace, including permanent deletion, team permissions, and all major features.",
    "admin": "Workspace-wide view access by default. Owner enables specific management or event permissions as needed.",
    "photographer": "Workspace-wide view access by default. Owner enables uploads, event creation, sharing, or AI tools per member.",
    "collaborator": "Restricted member. Sees assigned events only; Owner enables uploads or organizing permissions per member.",
    "organizer": "Scoped event coordinator. Sees assigned events only; Owner enables event details, sharing, or proofing permissions.",
}

# Account types allowed to create additional workspaces (`+ Create workspace`).
WORKSPACE_CREATOR_TYPES = ("studio", "organizer")


def can_create_workspace(account_type: str | None) -> bool:
    return account_type in WORKSPACE_CREATOR_TYPES


# Role tuples kept for DB queries & strict owner checks.
WRITE_ROLES = ("owner", "admin", "photographer")
OWNER_ONLY = ("owner",)
ACTIVITY_ROLES = ("owner", "admin")
EVENT_SCOPED_ROLES = ("collaborator", "organizer")

# Strictly Owner-only permissions: never delegatable to any non-owner role.
STRICT_OWNER_PERMISSIONS: frozenset[str] = frozenset(
    {
        "workspace.delete_data",
        "event.delete",
        "team.permissions",
    }
)

# Safe view-only baseline per role (no major writes or sensitive actions).
BASELINE_BY_ROLE: dict[str, frozenset[str]] = {
    "owner": frozenset(),  # owners receive everything in resolve_member_permissions
    "admin": frozenset({"workspace.view", "event.view", "assets.read", "storage.view"}),
    "photographer": frozenset({"workspace.view", "event.view", "assets.read", "storage.view"}),
    "collaborator": frozenset({"workspace.view", "event.view", "assets.read"}),
    "organizer": frozenset({"workspace.view", "event.view", "assets.read"}),
}

# Grouped catalog of granular permissions a Studio Owner can grant to team members.
PERMISSION_GROUPS: list[dict] = [
    {
        "id": "photos",
        "label": "Photos & Albums",
        "items": [
            {
                "key": "assets.upload",
                "label": "Upload photos",
                "description": "Upload new photos and manage active upload queues.",
            },
            {
                "key": "assets.write",
                "label": "Organize & tag photos",
                "description": "Move, favorite, tag, and hide photos in Photo Drive.",
            },
            {
                "key": "albums.write",
                "label": "Manage albums, folders & collections",
                "description": "Create, rename, reorder, and delete albums/folders, set album covers, and manage hand-picked collections.",
            },
            {
                "key": "assets.visibility",
                "label": "Unhide photos, highlights & removal requests",
                "description": "Show hidden photos to guests, curate Highlights, and resolve guest removal requests.",
            },
            {
                "key": "assets.trash",
                "label": "Move photos to trash & restore",
                "description": "Soft-trash photos and restore them from Trash (permanent deletion stays Owner-only).",
            },
            {
                "key": "uploads.review",
                "label": "Approve new uploads",
                "description": "Approve or reject photos that collaborators and organizers upload to events that ask for review first.",
            },
            {
                "key": "exports",
                "label": "Download originals & export ZIPs",
                "description": "Download original files and create studio ZIP exports.",
            },
        ],
    },
    {
        "id": "events",
        "label": "Events & Galleries",
        "items": [
            {
                "key": "events.create",
                "label": "Create new events",
                "description": "Create new face-matching events in this workspace.",
            },
            {
                "key": "galleries.create",
                "label": "Create new galleries",
                "description": "Create standalone portfolio/delivery galleries.",
            },
            {
                "key": "event.edit",
                "label": "Edit event details, cover & archive",
                "description": "Update event metadata, event cover, watermark text, and archive/restore events (permanent delete stays Owner-only).",
            },
            {
                "key": "events.team",
                "label": "Assign event team members",
                "description": "Assign or unassign collaborators and organizers on events.",
            },
        ],
    },
    {
        "id": "sharing",
        "label": "Sharing, Links & QR",
        "items": [
            {
                "key": "links.create",
                "label": "Create share links",
                "description": "Create new invite or password guest links (and open Guest preview).",
            },
            {
                "key": "links.qr",
                "label": "Create & view QR codes",
                "description": "Reveal active link URLs and generate/download QR posters and share kits.",
            },
            {
                "key": "links.download_toggle",
                "label": "Change Allow Downloads setting",
                "description": "Enable or disable guest downloads and choose web/original download quality.",
            },
            {
                "key": "links.otp_toggle",
                "label": "Change the e-mail code setting",
                "description": "Ask guests for an e-mail code on a link, or stop asking (test mode: nothing is sent yet).",
            },
            {
                "key": "links.replace",
                "label": "Replace links & QR codes",
                "description": "Rotate an active or legacy link with a new token and QR code.",
            },
            {
                "key": "links.revoke",
                "label": "Revoke share links",
                "description": "Revoke active links and sign out current guest sessions.",
            },
        ],
    },
    {
        "id": "ai",
        "label": "AI & Face Matching",
        "items": [
            {
                "key": "ai.rescan",
                "label": "Rescan photos & manage people",
                "description": "Access AI Delivery, trigger face rescans, exclude/hide faces, and manage People.",
            },
            {
                "key": "ai.face_toggle",
                "label": "Turn face matching on / off",
                "description": "Enable or disable biometric face search on an event.",
            },
        ],
    },
    {
        "id": "experience",
        "label": "Gallery Experience & Corporate",
        "items": [
            {
                "key": "design.manage",
                "label": "Edit & publish gallery design",
                "description": "Customize themes, layouts, fonts, cover framing, and publish gallery designs.",
            },
            {
                "key": "proofing.view",
                "label": "View client proofing",
                "description": "View proofing sessions, client selections, and review exports.",
            },
            {
                "key": "proofing.manage",
                "label": "Manage client proofing",
                "description": "Create proofing sessions, add client links, and approve/reopen selections.",
            },
            {
                "key": "invitation.view",
                "label": "View invitations & RSVP",
                "description": "View digital invitations and RSVP summary.",
            },
            {
                "key": "invitation.manage",
                "label": "Manage invitations & RSVP",
                "description": "Edit/publish invitations, configure RSVP rules, send reminders, and export replies.",
            },
            {
                "key": "analytics.view",
                "label": "View analytics",
                "description": "View event engagement, processing, and storage analytics.",
            },
            {
                "key": "analytics.manage",
                "label": "Pause guest access & manage report links",
                "description": "Pause/resume guest gallery access and toggle public report links.",
            },
            {
                "key": "sponsors.manage",
                "label": "Manage sponsors & photo overlay",
                "description": "Configure sponsor logos and watermark overlay placement.",
            },
            {
                "key": "leads.manage",
                "label": "View & export guest leads",
                "description": "Configure lead capture and view/export confirmed guest leads.",
            },
        ],
    },
    {
        "id": "crm",
        "label": "Studio CRM & Finance",
        "items": [
            {
                "key": "crm.view",
                "label": "View the studio CRM",
                "description": "See leads, contacts, jobs, the calendar, quotations, contracts and equipment (not invoice amounts or payments).",
            },
            {
                "key": "crm.manage",
                "label": "Manage leads, contacts, jobs & quotations",
                "description": "Create and edit leads, contacts, jobs, appointments, packages, templates, quotations, contracts and equipment, and link jobs to events.",
            },
            {
                "key": "finance.view",
                "label": "View invoices, payments & reports",
                "description": "See invoice amounts, payments, expenses, revenue and the finance reports.",
            },
            {
                "key": "finance.manage",
                "label": "Manage invoices, payments & expenses",
                "description": "Issue invoices, record payments and refunds, record expenses, and change currency and numbering.",
            },
        ],
    },
    {
        "id": "portfolio",
        "label": "Studio portfolio",
        "items": [
            {
                "key": "portfolio.manage",
                "label": "Build & publish the studio portfolio",
                "description": "Edit the public portfolio page, choose which photos may be shown publicly, publish or unpublish it, and set its address and search-engine choice.",
            },
        ],
    },
    {
        "id": "billing",
        "label": "Subscription & billing",
        "items": [
            {
                "key": "billing.view",
                "label": "View the plan, usage & invoices",
                "description": "See the workspace's plan, limits, usage, Event Passes and invoices.",
            },
            {
                "key": "billing.manage",
                "label": "Change the plan & pay",
                "description": "Choose or renew a plan, buy Event Passes and add-ons, cancel at the end of the period, and edit the billing details on invoices.",
            },
        ],
    },
    {
        "id": "admin",
        "label": "Workspace Administration",
        "items": [
            {
                "key": "team.view",
                "label": "View team members",
                "description": "View the workspace Team roster.",
            },
            {
                "key": "team.manage",
                "label": "Invite & remove team members",
                "description": "Invite or remove non-owner members (only Owners can change permissions or touch Owners/Admins).",
            },
            {
                "key": "workspace.manage",
                "label": "Edit studio brand & mail setup",
                "description": "Update workspace profile, logo, brand color, and e-mail delivery settings.",
            },
            {
                "key": "activity.view",
                "label": "View activity & audit logs",
                "description": "View workspace and event audit logs and deletion history.",
            },
        ],
    },
]

GRANTABLE_PERMISSIONS: frozenset[str] = frozenset(
    item["key"] for group in PERMISSION_GROUPS for item in group["items"]
)

ALL_PERMISSIONS: frozenset[str] = (
    GRANTABLE_PERMISSIONS
    | STRICT_OWNER_PERMISSIONS
    | frozenset().union(*BASELINE_BY_ROLE.values())
    | frozenset({"events.write", "sharing.manage", "settings.manage", "people.manage"})
)

SHARING_PERMISSIONS: frozenset[str] = frozenset(
    {
        "links.create",
        "links.qr",
        "links.download_toggle",
        "links.otp_toggle",
        "links.replace",
        "links.revoke",
    }
)

# Back-compat composite keys derived for portal helpers when checking coarse tab/feature visibility.
_IMPLIED: dict[str, frozenset[str]] = {
    "events.write": frozenset({"events.create", "galleries.create"}),
    "sharing.manage": SHARING_PERMISSIONS,
    "people.manage": frozenset({"ai.rescan"}),
    "settings.manage": frozenset(
        {"design.manage", "assets.visibility", "assets.trash", "event.edit", "ai.face_toggle"}
    ),
}

# Workspace-level keys exposed in MembershipOut.capabilities (keeps coarse workspace checks consistent).
WORKSPACE_CAPABILITIES: frozenset[str] = frozenset(
    {
        "workspace.view",
        "workspace.manage",
        "workspace.delete_data",
        "team.view",
        "team.manage",
        "team.permissions",
        "events.create",
        "galleries.create",
        "events.write",
        "storage.view",
        "activity.view",
        "crm.view",
        "crm.manage",
        "finance.view",
        "finance.manage",
        "portfolio.manage",
        "billing.view",
        "billing.manage",
    }
)

# The studio CRM is business-wide (clients, money) and so is the public portfolio (which photos the
# studio shows to the world): event-scoped roles can never hold them, even if a key were stored for them.
CRM_PERMISSIONS: frozenset[str] = frozenset(
    {
        "crm.view",
        "crm.manage",
        "finance.view",
        "finance.manage",
        "portfolio.manage",
        "billing.view",
        "billing.manage",
        "uploads.review",
    }
)

# Role assignment matrix: only Studio Owner can invite/manage Admins or Owners or permissions;
# members with `team.manage` (e.g. Admin) can only invite/manage photographer/collaborator/organizer.
ASSIGNABLE: dict[str, tuple[str, ...]] = {
    "owner": ROLES,
    "admin": ("photographer", "collaborator", "organizer"),
}
MANAGEABLE: dict[str, tuple[str, ...]] = {
    "owner": ROLES,
    "admin": ("photographer", "collaborator", "organizer"),
}
EVENT_ASSIGNABLE_ROLES = ("photographer", "collaborator", "organizer")


def normalize_grants(raw: Iterable[str] | None) -> list[str]:
    """Keep valid grantable permission keys in stable order, rejecting unknown/owner-only keys."""
    seen: list[str] = []
    for k in raw or ():
        if k in GRANTABLE_PERMISSIONS and k not in seen:
            seen.append(k)
    return seen


def validate_grants(raw: Iterable[str]) -> list[str]:
    out: list[str] = []
    for k in raw:
        if k in STRICT_OWNER_PERMISSIONS:
            raise ValueError(f"'{k}' is strictly Owner-only and cannot be granted to team members.")
        if k not in GRANTABLE_PERMISSIONS:
            raise ValueError(f"Unknown permission '{k}'.")
        if k not in out:
            out.append(k)
    return out


def resolve_member_permissions(role: str, granted: Iterable[str] | None = None) -> set[str]:
    """Every effective permission held by a workspace member."""
    if role == "owner":
        return set(ALL_PERMISSIONS)
    eff = set(BASELINE_BY_ROLE.get(role, frozenset()))
    eff |= set(normalize_grants(granted))
    if role in EVENT_SCOPED_ROLES:
        eff -= CRM_PERMISSIONS
    # Derive coarse composite capabilities for UI tab navigation where needed
    for coarse, sources in _IMPLIED.items():
        if eff & sources:
            eff.add(coarse)
    return eff


def has_perm(role: str | None, granted: Iterable[str] | None, perm: str) -> bool:
    if not role or role not in ROLES:
        return False
    if role == "owner":
        return True
    if perm in STRICT_OWNER_PERMISSIONS:
        return False
    return perm in resolve_member_permissions(role, granted)


def can(role: str | None, capability: str, granted: Iterable[str] | None = None) -> bool:
    return has_perm(role, granted, capability)


def event_can(role: str | None, capability: str, granted: Iterable[str] | None = None) -> bool:
    return has_perm(role, granted, capability)


def capabilities_of(role: str, granted: Iterable[str] | None = None) -> list[str]:
    eff = resolve_member_permissions(role, granted)
    return sorted(eff & WORKSPACE_CAPABILITIES)


def may_assign(actor: str, role: str) -> bool:
    return role in ASSIGNABLE.get(actor, ())


def may_manage(actor: str, target_role: str) -> bool:
    return target_role in MANAGEABLE.get(actor, ())
