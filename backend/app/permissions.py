"""Workspace roles and the server-enforced permission matrix (Phase 8).

One table decides what a role may do; endpoints ask `can(role, capability)` or use the role tuples
in `app.deps` (derived from here). Nothing about authorisation lives in the portal: it only hides
what the server would refuse anyway.

Roles
  owner         full control of the workspace (several owners are allowed; the last one is protected)
  admin         delegated studio administration (team, profile, events) - but never permanent deletion
  photographer  events, uploads, sharing
  collaborator  restricted: belongs to the workspace, reaches only events assigned to them (Phase 9)
  organizer     scoped event coordination: reaches only events assigned to them (Phase 9)

Platform-wide administration is a different thing and belongs to Phase 22.
"""

from __future__ import annotations

ROLES = ("owner", "admin", "photographer", "collaborator", "organizer")
ROLE_LABELS = {
    "owner": "Studio owner",
    "admin": "Studio admin",
    "photographer": "Photographer",
    "collaborator": "Collaborator",
    "organizer": "Event organizer",
}
ROLE_SUMMARY = {
    "owner": "Full control of the workspace, including permanent deletion and the team.",
    "admin": "Runs the studio day to day: team, profile and events. Cannot delete photos for good.",
    "photographer": "Creates events, uploads and shares photos.",
    "collaborator": "Restricted member. Sees event data only once it is assigned to them.",
    "organizer": "Coordinates specific events. Sees event data only once it is assigned to them.",
}

CAPABILITIES: dict[str, tuple[str, ...]] = {
    "workspace.view": ROLES,
    "workspace.manage": ("owner", "admin"),  # profile, brand, settings, onboarding
    "workspace.delete_data": ("owner",),  # permanent deletion of photos / events (Phase 6.5/7)
    "team.view": ("owner", "admin"),
    "team.manage": ("owner", "admin"),
    "events.write": ("owner", "admin", "photographer"),
    "storage.view": ("owner", "admin", "photographer"),
    "activity.view": ("owner", "admin"),
}

# which roles each actor may hand out / modify / remove (privilege-escalation guard)
ASSIGNABLE: dict[str, tuple[str, ...]] = {
    "owner": ROLES,
    "admin": ("photographer", "collaborator", "organizer"),
}
MANAGEABLE: dict[str, tuple[str, ...]] = {  # roles an actor may change or remove
    "owner": ROLES,
    "admin": ("photographer", "collaborator", "organizer"),
}

# role tuples used by the older endpoints (`app.deps` re-exports them)
WRITE_ROLES = CAPABILITIES["events.write"]
OWNER_ONLY = CAPABILITIES["workspace.delete_data"]
ACTIVITY_ROLES = CAPABILITIES["activity.view"]


# Event-scoped access (Phase 9). Collaborators and organisers reach ONLY the events they are assigned
# to, and only through these capabilities. Anything not listed here is denied to them. Owners, admins
# and photographers keep workspace-wide access (the established policy), so assignment does not limit them.
EVENT_SCOPED_ROLES = ("collaborator", "organizer")
EVENT_CAPABILITIES: dict[str, frozenset[str]] = {
    # works on the material: sees the event, views and uploads photos, organises albums and folders
    "collaborator": frozenset(
        {
            "event.view",
            "assets.read",
            "assets.write",
            "albums.write",
            "proofing.view",
            "invitation.view",
            "analytics.view",  # aggregate numbers only (Phase 18)
        }
    ),
    # coordinates: sees the event and photos, edits its details and client information, manages guest links
    "organizer": frozenset(
        {
            "event.view",
            "assets.read",
            "event.edit",
            "sharing.manage",
            "proofing.view",
            "proofing.manage",
            "invitation.view",
            "invitation.manage",
            "analytics.view",
            "leads.manage",  # the organizer owns the leads the guests agreed to share (Phase 18)
        }
    ),
}
EVENT_ASSIGNABLE_ROLES = (
    "photographer",
    "collaborator",
    "organizer",
)  # owners/admins are always in


def event_can(role: str | None, capability: str) -> bool:
    return role is not None and capability in EVENT_CAPABILITIES.get(role, frozenset())


def can(role: str | None, capability: str) -> bool:
    return role is not None and role in CAPABILITIES.get(capability, ())


def capabilities_of(role: str) -> list[str]:
    return sorted(c for c, roles in CAPABILITIES.items() if role in roles)


def may_assign(actor: str, role: str) -> bool:
    return role in ASSIGNABLE.get(actor, ())


def may_manage(actor: str, target_role: str) -> bool:
    return target_role in MANAGEABLE.get(actor, ())
