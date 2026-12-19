"""Relational model (PostgreSQL is the source of truth).

Tenant/event consistency is enforced by the database with composite foreign keys: a child row
can only point at a parent that has the SAME org_id / event_id, so a bug in application code
cannot attach a photo of one event to an album of another.

Phase 3 adds: guest_session, consent_record, guest_match, favorite.
Phase 5 adds: deletion_tombstone, export_job, face_suppression, event.watermark_text, access_grant.download_quality,
media_asset.faces_excluded_at.
Phase 6 adds: upload_session, usage_ledger, storage_migration(+_item); organization.storage_quota_bytes;
storage_object.bucket/version_id/etag/checksum_source/recipe; media_asset trash + allow-listed metadata;
processing_job lease_token/failure_code/timings; export_job.storage_backend.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

EMBED_DIM = 128  # SFace

from app.permissions import ROLES

ACCOUNT_TYPES = ("photographer", "studio", "organizer")
ONBOARDING_STATUSES = ("pending", "completed", "skipped")
ASSET_STATUSES = ("uploaded", "processing", "ready", "quarantined", "failed")
JOB_STATES = ("queued", "leased", "succeeded", "failed")
STORAGE_KINDS = ("original", "thumb", "preview")
DOWNLOAD_QUALITIES = ("web", "original")
EXPORT_STATES = ("queued", "running", "ready", "failed", "expired")
EXPORT_SCOPES = ("all", "matches", "favorites", "event", "selected")
MAX_WATERMARK_CHARS = 60
EVENT_KINDS = ("event", "gallery")  # a standalone gallery is an event record with kind "gallery"
COLLECTION_KINDS = ("manual", "tag")
MAX_TAG_CHARS = 30
MAX_FOLDER_DEPTH = 64
UPLOAD_STATES = (
    "created",
    "uploading",
    "finalizing",
    "verified",
    "rejected",
    "canceled",
    "expired",
)
UPLOAD_ACTIVE_STATES = ("created", "uploading", "finalizing")  # these hold a quota reservation
UPLOAD_MODES = ("single", "multipart")
LEDGER_ENTRIES = ("reserve", "commit", "release")
MIGRATION_STATES = ("planned", "running", "verified", "cutover", "rolled_back", "failed")
MIGRATION_ITEM_STATES = (
    "pending",
    "copied",
    "verified",
    "switched",
    "rolled_back",
    "failed",
    "skipped",
)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(sa.Uuid, primary_key=True, server_default=text("gen_random_uuid()"))


def created() -> Mapped[datetime]:
    return mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


class Organization(Base):
    __tablename__ = "organization"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(sa.Text)
    # Phase 6: cap on ORIGINAL bytes (plus bytes reserved by pending uploads). NULL = the
    # AFM_DEFAULT_ORG_QUOTA_BYTES default, which itself defaults to "no limit".
    storage_quota_bytes: Mapped[int | None] = mapped_column(sa.BigInteger)
    # Phase 8: studio profile, brand, preferences and onboarding progress of the workspace
    business_type: Mapped[str | None] = mapped_column(sa.Text)
    description: Mapped[str | None] = mapped_column(sa.Text)
    contact_email: Mapped[str | None] = mapped_column(sa.Text)
    contact_phone: Mapped[str | None] = mapped_column(sa.Text)
    website: Mapped[str | None] = mapped_column(sa.Text)
    location: Mapped[str | None] = mapped_column(sa.Text)
    social_links: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # 22.7: studio details the studio chose NOT to show guests: "website", "social:<name>"
    guest_hidden: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    brand_color: Mapped[str | None] = mapped_column(sa.Text)  # "#rrggbb"
    settings: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    interests: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    preferred_modules: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    onboarding_status: Mapped[str] = mapped_column(sa.Text, server_default="completed")
    logo_data: Mapped[bytes | None] = mapped_column(sa.LargeBinary)  # <= 512 px PNG, kept in the DB
    logo_content_type: Mapped[str | None] = mapped_column(sa.Text)
    logo_sha256: Mapped[str | None] = mapped_column(sa.Text)
    logo_updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # Phase 22: a platform administrator can suspend a workspace (no new uploads, events, links;
    # the public portfolio goes offline). Nothing is deleted or hidden from the owner.
    suspended_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    suspended_reason: Mapped[str | None] = mapped_column(sa.Text)
    # 22.2: an owner asked for the workspace to be deleted. Until `deletion_due_at` it can be undone;
    # then everything is removed and the row stays as an empty shell (`deleted_at`), because the
    # invoices issued to it must be kept.
    deletion_requested_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    deletion_due_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    deletion_requested_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("onboarding_status", ONBOARDING_STATUSES), name="onboarding_valid"),
        CheckConstraint(
            "storage_quota_bytes IS NULL OR storage_quota_bytes >= 0",
            name="storage_quota_non_negative",
        ),
    )


class User(Base):
    __tablename__ = "app_user"  # "user" is reserved in PostgreSQL
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(sa.Text)  # stored lower-cased
    password_hash: Mapped[str] = mapped_column(sa.Text)
    display_name: Mapped[str] = mapped_column(sa.Text)
    is_active: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    account_type: Mapped[str | None] = mapped_column(sa.Text)  # chosen at registration (Phase 8)
    preferences: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Phase 22: set when the person opened the signed link sent to this address (P14-2). The
    # platform-admin flag is set only from the server command line, never through the API.
    email_verified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    is_platform_admin: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # 22.2: a change of address waits for the link sent to the new one; the old one can undo it for
    # a while (and nobody else may register it meanwhile).
    pending_email: Mapped[str | None] = mapped_column(sa.Text)
    previous_email: Mapped[str | None] = mapped_column(sa.Text)
    previous_email_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # 22.3: a mobile number the person proved by a code; only then may SMS or WhatsApp go to it
    phone: Mapped[str | None] = mapped_column(sa.Text)
    phone_verified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # 22.2: account deletion, undoable until `deletion_due_at`; afterwards the row is anonymised
    # (`deleted_at`) so records that must be kept still point somewhere.
    deletion_requested_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    deletion_due_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # 22.2: one-time codes. The secret is encrypted (app.secretbox); recovery codes are hashes.
    totp_secret_enc: Mapped[str | None] = mapped_column(sa.Text)
    totp_enabled_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    totp_last_step: Mapped[int | None] = mapped_column(sa.BigInteger)
    recovery_codes: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("email"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )


class Membership(Base):
    __tablename__ = "membership"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(sa.Text)
    permissions: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="role_valid"),)


class WorkspaceInvitation(Base):
    """An invitation to join a workspace. Only the SHA-256 of the secret link token is stored; the
    token is shown once to the inviter. Single use (accepted_at), time limited (expires_at)."""

    __tablename__ = "workspace_invitation"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(sa.Text)  # lower-cased
    role: Mapped[str] = mapped_column(sa.Text)
    permissions: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    token_hash: Mapped[str] = mapped_column(sa.Text)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("token_hash"),
        CheckConstraint(_in("role", ROLES), name="role_valid"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        Index("ix_workspace_invitation_org_id", "org_id"),
        Index(
            "uq_workspace_invitation_pending",
            "org_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )


class Notification(Base):
    """In-app notification for one user inside one workspace (Phase 8 foundation)."""

    __tablename__ = "notification"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("app_user.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.Text)  # e.g. "team.joined"
    title: Mapped[str] = mapped_column(sa.Text)
    body: Mapped[str | None] = mapped_column(sa.Text)
    link: Mapped[str | None] = mapped_column(sa.Text)  # an in-app path, never an external URL
    created_at: Mapped[datetime] = created()
    read_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        Index("ix_notification_user_id_org_id_created_at", "user_id", "org_id", "created_at"),
    )


class UserSession(Base):
    """Server-side session. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "user_session"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("app_user.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(sa.Text)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    label: Mapped[str | None] = mapped_column(sa.Text)  # coarse "Chrome on Windows"; no IP address
    # 22.2: when the password was last typed in this session (risky actions need it to be recent)
    reauth_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("token_hash"), Index("ix_user_session_user_id", "user_id"))


class Event(Base):
    __tablename__ = "event"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(sa.Text)
    event_date: Mapped[date | None] = mapped_column(sa.Date)
    state: Mapped[str] = mapped_column(sa.Text, server_default="active")
    # Phase 15: "gallery" = a standalone gallery (same engine, no face matching), "event" = everything else
    kind: Mapped[str] = mapped_column(sa.Text, server_default="event")
    # Biometric processing is OFF unless the owner deliberately enables it for this event.
    face_search_enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # Text stamped across guest-facing previews and web-size downloads (NULL = no watermark).
    # Originals are never stamped: the photographer decides per link who may have those.
    watermark_text: Mapped[str | None] = mapped_column(sa.Text)
    # 22.5: the keepsake window. NULL `keepsake_from` (every event made before 22.5) never closes.
    keepsake_from: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    keepsake_extended_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    keepsake_warned_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    sponsor_strip: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    # Phase 9: descriptive details, all optional. Whether an event is "published" is NOT stored: it is
    # derived from having a live guest link, so no existing private event can become public by accident.
    event_type: Mapped[str | None] = mapped_column(sa.Text)
    end_date: Mapped[date | None] = mapped_column(sa.Date)
    location: Mapped[str | None] = mapped_column(sa.Text)
    description: Mapped[str | None] = mapped_column(sa.Text)
    client_name: Mapped[str | None] = mapped_column(sa.Text)
    client_email: Mapped[str | None] = mapped_column(sa.Text)
    client_phone: Mapped[str | None] = mapped_column(sa.Text)
    internal_notes: Mapped[str | None] = mapped_column(sa.Text)
    cover_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey(
            "media_asset.id", ondelete="SET NULL", use_alter=True, name="fk_event_cover_asset"
        )
    )
    # Phase 18: "pause guest access" - while set, no guest can enter or keep browsing (staff previews
    # still work). The note is shown to guests, so it is plain text the host wrote for them.
    guest_paused_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    guest_pause_note: Mapped[str | None] = mapped_column(sa.Text)
    # Phase 22 (P11-8): when set, photos uploaded by collaborators and organisers wait hidden for a
    # writer's approval. A product setting per event, not a feature flag.
    review_new_uploads: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # Phase 22 (P13-2): the saved QR poster design (strict JSON, see app.poster_design)
    poster_design: Mapped[dict | None] = mapped_column(JSONB)
    # Phase 25: gallery access controls. The two PINs are kept ENCRYPTED (app.secretbox) because the
    # studio reads them back to tell clients; they are a deterrent, not strong security (4 to 8
    # digits, attempt-limited). `gallery_expires_at` closes the gallery to guests at that moment
    # (the studio keeps every photo); `view_only` switches guest downloads off for every link.
    view_pin_enc: Mapped[str | None] = mapped_column(sa.Text)
    download_pin_enc: Mapped[str | None] = mapped_column(sa.Text)
    gallery_expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    view_only: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_event_id_org_id"),  # target for composite FKs
        CheckConstraint(_in("state", ("active", "archived")), name="state_valid"),
        CheckConstraint(_in("kind", EVENT_KINDS), name="kind_valid"),
        CheckConstraint(
            f"watermark_text IS NULL OR (length(trim(watermark_text)) BETWEEN 1 AND {MAX_WATERMARK_CHARS})",
            name="watermark_text_length",
        ),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(
            "guest_pause_note IS NULL OR length(guest_pause_note) <= 200", name="pause_note_length"
        ),
        Index("ix_event_org_id", "org_id"),
    )


class EventAssignment(Base):
    """Phase 9: a workspace member who is assigned to one event. For collaborators and organisers this
    is what grants access at all; removing the row ends it on the next request."""

    __tablename__ = "event_assignment"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("app_user.id", ondelete="CASCADE"))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    # 22.7: a time-limited assignment ends by itself (access is refused from this moment; the worker removes the row)
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("event_id", "user_id", name="uq_event_assignment_event_user"),
        Index("ix_event_assignment_user_id", "user_id"),
    )


class AiUsage(Base):
    """One row per AI request attempt: the budget ledger. Holds no prompt or output text."""

    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    tool: Mapped[str] = mapped_column(sa.Text)
    model: Mapped[str] = mapped_column(sa.Text)
    status: Mapped[str] = mapped_column(sa.Text)  # reserved|ok|rate_limited|timeout|error|invalid
    prompt_tokens: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    completion_tokens: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        Index("ix_ai_usage_created_at", "created_at"),
        Index("ix_ai_usage_org_id_created_at", "org_id", "created_at"),
    )


class WorkspaceNameHistory(Base):
    """22.7: every earlier name of a workspace, so a rename can always be traced."""

    __tablename__ = "workspace_name_history"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    old_name: Mapped[str] = mapped_column(sa.Text)
    new_name: Mapped[str] = mapped_column(sa.Text)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    changed_at: Mapped[datetime] = created()
    __table_args__ = (Index("ix_workspace_name_history_org_id", "org_id", "changed_at"),)


class WorkerHeartbeat(Base):
    """The background worker writes a line here every few seconds, so the portal can say honestly when
    nothing is processing photos."""

    __tablename__ = "worker_heartbeat"
    worker_id: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    started_at: Mapped[datetime] = created()
    seen_at: Mapped[datetime] = created()


class Album(Base):
    __tablename__ = "album"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    title: Mapped[str] = mapped_column(sa.Text)
    # 22.7: what the database compares to keep names unique within an event
    title_key: Mapped[str] = mapped_column(sa.Text, sa.Computed("lower(trim(title))", persisted=True))
    position: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    cover_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey(
            "media_asset.id", ondelete="SET NULL", use_alter=True, name="fk_album_cover_asset"
        )
    )
    cover_x: Mapped[int] = mapped_column(sa.SmallInteger, server_default=text("50"))
    cover_y: Mapped[int] = mapped_column(sa.SmallInteger, server_default=text("50"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "event_id", name="uq_album_id_event_id"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("cover_x BETWEEN 0 AND 100", name="cover_x_range"),
        CheckConstraint("cover_y BETWEEN 0 AND 100", name="cover_y_range"),
        Index("ix_album_event_id", "event_id"),
        Index("uq_album_event_title", "event_id", "title_key", unique=True),
    )


class Folder(Base):
    """Logical folder (adjacency list). Paths are never used as storage keys."""

    __tablename__ = "folder"
    id: Mapped[uuid.UUID] = pk()
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    album_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    name_key: Mapped[str] = mapped_column(sa.Text, sa.Computed("lower(trim(name))", persisted=True))
    parent_key: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.Computed("coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)", persisted=True)
    )
    depth: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    cover_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey(
            "media_asset.id", ondelete="SET NULL", use_alter=True, name="fk_folder_cover_asset"
        )
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["album_id", "event_id"], ["album.id", "album.event_id"], ondelete="CASCADE"
        ),
        # a parent must live in the same album
        ForeignKeyConstraint(
            ["parent_id", "album_id"], ["folder.id", "folder.album_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "album_id", name="uq_folder_id_album_id"),
        CheckConstraint("length(trim(name)) > 0 AND name !~ '[/\\\\]'", name="name_valid"),
        CheckConstraint(f"depth BETWEEN 1 AND {MAX_FOLDER_DEPTH}", name="depth_valid"),
        CheckConstraint("parent_id IS DISTINCT FROM id", name="not_own_parent"),
        Index("ix_folder_album_id_parent_id", "album_id", "parent_id"),
        Index("uq_folder_album_parent_name", "album_id", "parent_key", "name_key", unique=True),
    )


class MediaAsset(Base):
    __tablename__ = "media_asset"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    album_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    original_filename: Mapped[str] = mapped_column(sa.Text)  # display only, never a path
    content_type: Mapped[str] = mapped_column(sa.Text)
    byte_size: Mapped[int] = mapped_column(sa.BigInteger)
    sha256: Mapped[str] = mapped_column(sa.Text)
    status: Mapped[str] = mapped_column(sa.Text, server_default="uploaded")
    failure_reason: Mapped[str | None] = mapped_column(sa.Text)
    width: Mapped[int | None] = mapped_column(sa.Integer)
    height: Mapped[int | None] = mapped_column(sa.Integer)
    captured_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=False))
    # face indexing state (NULL = not indexed). Model keys are recorded with every embedding.
    faces_detected: Mapped[int | None] = mapped_column(sa.Integer)
    faces_indexed: Mapped[int | None] = mapped_column(sa.Integer)
    face_index_models: Mapped[str | None] = mapped_column(sa.Text)
    # photographer can hide a photo from every guest view (listing, files, search, matches)
    hidden_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # photographer opted this photo out of face matching (e.g. a bystander asked): no vectors kept
    faces_excluded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    # Phase 27.1: the link a guest photo came through (a link, never a person)
    source_grant_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("access_grant.id", ondelete="SET NULL")
    )
    # Phase 6 trash: a trashed photo is also hidden from every guest view (hidden_by_trash), is not
    # processed, and is physically removed only by an explicit purge (or an opt-in retention sweep).
    deleted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    hidden_by_trash: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # allow-listed metadata only (no GPS, serials, comments, owner names); NULL = unknown
    camera_make: Mapped[str | None] = mapped_column(sa.Text)
    camera_model: Mapped[str | None] = mapped_column(sa.Text)
    exif_orientation: Mapped[int | None] = mapped_column(sa.SmallInteger)
    image_format: Mapped[str | None] = mapped_column(sa.Text)
    failure_code: Mapped[str | None] = mapped_column(
        sa.Text
    )  # stable, safe code (see app.imagepolicy)
    # Phase 10: the photographer's own favourite flag (not the guests' favourites) and descriptive tags
    favorite: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    tags: Mapped[list[str]] = mapped_column(ARRAY(sa.Text), server_default=text("'{}'"))
    # Phase 22 (P11-8): NULL = never needed review; pending photos are also hidden (hidden_at)
    review_state: Mapped[str | None] = mapped_column(sa.Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # Phase 22 (P12-5): fingerprint of the quality gate used when the faces were indexed
    face_index_gate: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(
            "review_state IS NULL OR review_state IN ('pending', 'approved', 'rejected')",
            name="review_state_valid",
        ),
        Index("ix_media_asset_tags", "tags", postgresql_using="gin"),
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["album_id", "event_id"], ["album.id", "album.event_id"], ondelete="SET NULL (album_id)"
        ),
        ForeignKeyConstraint(
            ["folder_id", "album_id"],
            ["folder.id", "folder.album_id"],
            ondelete="SET NULL (folder_id)",
        ),
        UniqueConstraint("id", "event_id", name="uq_media_asset_id_event_id"),
        UniqueConstraint("id", "org_id", name="uq_media_asset_id_org_id"),
        # exact-duplicate bytes inside one event collapse to one asset (never across events/tenants)
        UniqueConstraint("event_id", "sha256", name="uq_media_asset_event_id_sha256"),
        CheckConstraint(_in("status", ASSET_STATUSES), name="status_valid"),
        CheckConstraint("folder_id IS NULL OR album_id IS NOT NULL", name="folder_needs_album"),
        CheckConstraint("byte_size > 0", name="byte_size_positive"),
        CheckConstraint(
            "exif_orientation IS NULL OR exif_orientation BETWEEN 1 AND 8",
            name="exif_orientation_valid",
        ),
        Index("ix_media_asset_event_id_created_at", "event_id", "created_at"),
        Index(
            "ix_media_asset_event_id_deleted_at",
            "event_id",
            "deleted_at",
            postgresql_where=text("deleted_at IS NOT NULL"),
        ),
        # Phase 23: "the first visible photo in shot order" (guest home) reads the first index entry
        Index(
            "ix_media_asset_event_gallery_order",
            "event_id",
            text("captured_at ASC NULLS LAST"),
            "created_at",
            "id",
            postgresql_where=text("hidden_at IS NULL AND deleted_at IS NULL"),
        ),
    )


class StorageObject(Base):
    """One stored blob (original or derivative) belonging to an asset."""

    __tablename__ = "storage_object"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    kind: Mapped[str] = mapped_column(sa.Text)
    backend: Mapped[str] = mapped_column(sa.Text, server_default="local")
    key: Mapped[str] = mapped_column(sa.Text)  # opaque: org/event/asset/kind.ext, built from UUIDs
    content_type: Mapped[str] = mapped_column(sa.Text)
    byte_size: Mapped[int] = mapped_column(sa.BigInteger)
    sha256: Mapped[str] = mapped_column(sa.Text)
    # Phase 6: where exactly the bytes live and how they were verified. `backend` is a provider id
    # in the storage registry; `bucket` pins the bucket so a re-pointed provider cannot serve it.
    bucket: Mapped[str | None] = mapped_column(sa.Text)
    version_id: Mapped[str | None] = mapped_column(sa.Text)
    etag: Mapped[str | None] = mapped_column(sa.Text)  # opaque; NOT a content digest
    checksum_source: Mapped[str | None] = mapped_column(sa.Text)  # e.g. "server_stream_sha256"
    recipe: Mapped[str | None] = mapped_column(
        sa.Text
    )  # derivatives: the recipe version that made it
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "org_id"], ["media_asset.id", "media_asset.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("asset_id", "kind", name="uq_storage_object_asset_id_kind"),
        UniqueConstraint("backend", "key", name="uq_storage_object_backend_key"),
        CheckConstraint(_in("kind", STORAGE_KINDS), name="kind_valid"),
    )


class FaceEmbedding(Base):
    """Event-local face vector. Never queried across events; deleted with the asset/event or
    when face search is switched off. `embedder_key`/`detector_key` pin the producing models."""

    __tablename__ = "face_embedding"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    box_x: Mapped[int] = mapped_column(sa.Integer)
    box_y: Mapped[int] = mapped_column(sa.Integer)
    box_w: Mapped[int] = mapped_column(sa.Integer)
    box_h: Mapped[int] = mapped_column(sa.Integer)
    det_score: Mapped[float] = mapped_column(sa.Float)
    quality: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    detector_key: Mapped[str] = mapped_column(sa.Text)
    embedder_key: Mapped[str] = mapped_column(sa.Text)
    embedding = mapped_column(Vector(EMBED_DIM), nullable=False)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        Index("ix_face_embedding_event_id_embedder_key", "event_id", "embedder_key"),
        Index("ix_face_embedding_asset_id", "asset_id"),
    )


class AccessGrant(Base):
    """How a guest may enter an event (used by the Phase 3 guest API)."""

    __tablename__ = "access_grant"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    album_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)  # NULL = whole event
    kind: Mapped[str] = mapped_column(sa.Text)
    label: Mapped[str | None] = mapped_column(sa.Text)  # photographer's note, e.g. "Bride's family"
    # Every grant is a secret link; only its SHA-256 is stored (shown to the photographer once).
    token_hash: Mapped[str] = mapped_column(sa.Text)
    # kind "password" = the link AND a shared password (second factor); "invite" = link only
    password_hash: Mapped[str | None] = mapped_column(sa.Text)
    can_download: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # Phase 27.1: guests who come in through this link may add photos (held for the studio's approval)
    can_upload: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # what a download gives: "web" = the preview-size derivative, "original" = the photographer's
    # full-resolution file with its metadata cut out (never the file as uploaded)
    download_quality: Mapped[str] = mapped_column(sa.Text, server_default="web")
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    revoke_reason: Mapped[str | None] = mapped_column(sa.Text)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("access_grant.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    # Phase 11: a short-lived grant created by the photographer's "preview as a guest". Its secret is
    # never shown, it is never listed as a link, never makes the event "published" and its sessions
    # are not guest activity. `preview_of_kind` is the access kind it imitates (e.g. "password").
    preview: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    preview_of_kind: Mapped[str | None] = mapped_column(sa.Text)
    # 22.7: a studio preview of one proofing client's page (read-only: a preview never marks anything)
    preview_client_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    # Phase 15: a link may be scoped to ONE collection instead of an album (never both). A preview
    # with preview_draft shows the unpublished gallery design instead of the published one.
    collection_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    # Phase 26.1: a "quick share" link shows exactly ONE photo (never with an album or a collection)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("media_asset.id", ondelete="CASCADE")
    )
    preview_draft: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    require_otp: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["album_id", "event_id"], ["album.id", "album.event_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["collection_id", "event_id"],
            ["collection.id", "collection.event_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(CASE WHEN album_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN collection_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN asset_id IS NULL THEN 0 ELSE 1 END) <= 1",
            name="one_scope",
        ),
        UniqueConstraint("token_hash"),
        CheckConstraint(_in("kind", ("invite", "password")), name="kind_valid"),
        CheckConstraint(_in("download_quality", DOWNLOAD_QUALITIES), name="download_quality_valid"),
        CheckConstraint(
            "(kind = 'password') = (password_hash IS NOT NULL)", name="password_matches_kind"
        ),
        Index("ix_access_grant_event_id", "event_id"),
    )


class ProcessingJob(Base):
    """Durable job queue (PostgreSQL, FOR UPDATE SKIP LOCKED leases). The job row is inserted in
    the same transaction as the state change that requires it (outbox pattern)."""

    __tablename__ = "processing_job"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(sa.Text)
    dedupe_key: Mapped[str] = mapped_column(sa.Text)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    state: Mapped[str] = mapped_column(sa.Text, server_default="queued")
    attempts: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(sa.Integer, server_default=text("3"))
    run_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    leased_by: Mapped[str | None] = mapped_column(sa.Text)
    lease_expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(sa.Text)
    # Phase 6: a fresh token per lease, checked again before the worker commits, so a worker whose
    # lease expired (and was re-claimed) can never commit over the new holder.
    lease_token: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    failure_code: Mapped[str | None] = mapped_column(sa.Text)
    started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("dedupe_key"),
        CheckConstraint(_in("state", JOB_STATES), name="state_valid"),
        CheckConstraint(_in("kind", ("process_asset", "index_faces")), name="kind_valid"),
        Index("ix_processing_job_state_run_at", "state", "run_at"),
        Index("ix_processing_job_event_id_state", "event_id", "state"),
    )


class AuditEvent(Base):
    """Who did what. Never contains biometrics, selfies, signed URLs or tokens."""

    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    action: Mapped[str] = mapped_column(sa.Text)
    object_type: Mapped[str | None] = mapped_column(sa.Text)
    object_id: Mapped[str | None] = mapped_column(sa.Text)
    decision: Mapped[str] = mapped_column(sa.Text, server_default="allow")
    meta: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        Index("ix_audit_event_org_id_created_at", "org_id", "created_at"),
        Index("ix_audit_event_event_id_created_at", "event_id", "created_at"),
    )


class GuestSession(Base):
    """A guest's short-lived, revocable entry into ONE event through ONE grant. Every request
    re-validates the session and its grant, so revoking a grant ends access immediately."""

    __tablename__ = "guest_session"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("access_grant.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(sa.Text)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    search_count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    contact_channel: Mapped[str | None] = mapped_column(sa.Text)
    contact_value: Mapped[str | None] = mapped_column(sa.Text)
    otp_verified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # Phase 25: set when this guest typed the right download PIN (only matters if the event has one)
    downloads_unlocked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # Phase 27: this visit gave the details the gallery asked for (not linked to the lead row)
    lead_gate_passed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("token_hash"),
        Index("ix_guest_session_grant_id", "grant_id"),
        Index("ix_guest_session_expires_at", "expires_at"),
    )


class ConsentRecord(Base):
    """Evidence that a guest agreed to a specific processing purpose (notice version + time).
    Survives the guest session (it holds no biometric data and no personal identifiers); it is
    removed with the event."""

    __tablename__ = "consent_record"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    guest_session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("guest_session.id", ondelete="SET NULL")
    )
    purpose: Mapped[str] = mapped_column(sa.Text)
    notice_version: Mapped[str] = mapped_column(sa.Text)
    granted_at: Mapped[datetime] = created()
    withdrawn_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint(_in("purpose", ("selfie_search",)), name="purpose_valid"),
        Index("ix_consent_record_guest_session_id", "guest_session_id"),
    )


class GuestMatch(Base):
    """Photos matched to a guest's selfie, kept only so the guest can come back to them during
    the session. Rank only (no similarity scores). Deleted on consent withdrawal, exit, session
    expiry, or when face search is switched off for the event."""

    __tablename__ = "guest_match"
    guest_session_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("guest_session.id", ondelete="CASCADE"), primary_key=True
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    rank: Mapped[int] = mapped_column(sa.Integer)
    # 22.2: which detected face on the photo matched, so a "remove my face" request can name it. No
    # score; the face row may be gone by the time it is used.
    face_id: Mapped[int | None] = mapped_column(sa.BigInteger)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        Index("ix_guest_match_event_id", "event_id"),
    )


class EventHighlight(Base):
    """A photo the photographer chose to feature on the guest Highlights page (ordered).

    Choosing is deliberate: nothing is added automatically. Guests only ever see a highlight that
    still passes `visible_asset_filter`, so hiding or trashing the photo removes it from their view."""

    __tablename__ = "event_highlight"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    position: Mapped[int] = mapped_column(sa.Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("event_id", "asset_id"),
        Index("ix_event_highlight_event_position", "event_id", "position"),
    )


class Favorite(Base):
    __tablename__ = "favorite"
    guest_session_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("guest_session.id", ondelete="CASCADE"), primary_key=True
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
    )


class AssetTally(Base):
    """Phase 27: how many guests hearted / downloaded one photo. Counts only: no guest, session,
    address or time is stored, so it can never be joined to a person. Survives the guest sessions."""

    __tablename__ = "asset_tally"
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    hearts: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    downloads: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        CheckConstraint("hearts >= 0 AND downloads >= 0", name="non_negative"),
        Index("ix_asset_tally_event_hearts", "event_id", sa.text("hearts DESC")),
        Index("ix_asset_tally_event_downloads", "event_id", sa.text("downloads DESC")),
    )


class FavouriteList(Base):
    """Phase 27.2: a guest's hearted photos, e-mailed to them. A snapshot of photo ids only.

    It has NO column pointing at a guest session, a link or a lead, so it can never be joined to what
    a guest looked at or to the "stay in touch" list. The address is kept ONLY when the guest also
    asked to share the picks with the studio (and only the studio sees it once the address owner has
    confirmed on the page); otherwise the address lives in the queued mail and nowhere else."""

    __tablename__ = "favourite_list"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("event.id", ondelete="CASCADE"))
    asset_ids: Mapped[list] = mapped_column(JSONB)
    share_requested: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    share_confirmed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    email: Mapped[str | None] = mapped_column(sa.Text)  # only while a share is asked for
    notice_text: Mapped[str | None] = mapped_column(sa.Text)  # the words the guest agreed to
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))  # when the link stops opening
    __table_args__ = (
        CheckConstraint("share_requested OR (email IS NULL AND notice_text IS NULL)", name="email_only_when_shared"),
        Index("ix_favourite_list_event", "event_id"),
    )


class DeletionTombstone(Base):
    """Proof that something was deleted, and the reliable queue that removes its stored files.

    Written in the SAME transaction that deletes the rows, so a crash can never leave stored
    files that nothing remembers. The worker removes `storage_keys` (idempotent, retried with
    backoff) and stamps `completed_at`, after which the key list is emptied. A tombstone holds ids,
    counts and times only: no names, photos, face data or anything identifying.
    """

    __tablename__ = "deletion_tombstone"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)  # no FK: it outlives the event
    kind: Mapped[str] = mapped_column(sa.Text)
    subject_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    asset_count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    storage_keys: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    attempts: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    last_error: Mapped[str | None] = mapped_column(sa.Text)
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("kind", ("asset", "event", "export")), name="kind_valid"),
        Index("ix_deletion_tombstone_org_id_created_at", "org_id", "created_at"),
        Index(
            "ix_deletion_tombstone_pending",
            "next_attempt_at",
            postgresql_where=text("completed_at IS NULL"),
        ),
    )


class ExportJob(Base):
    """A ZIP being built (or built) for a guest or a photographer.

    The photo list is fixed when the export is requested, from the same visibility rule the
    gallery uses, so a ZIP can never contain more than the requester could already see. The ZIP
    lives in storage until `expires_at` (or until the guest's session ends), then it is deleted.
    """

    __tablename__ = "export_job"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    guest_session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("guest_session.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="CASCADE")
    )
    scope: Mapped[str] = mapped_column(sa.Text)
    quality: Mapped[str] = mapped_column(sa.Text)
    asset_ids: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    state: Mapped[str] = mapped_column(sa.Text, server_default="queued")
    attempts: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    lease_expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    file_count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    byte_size: Mapped[int | None] = mapped_column(sa.BigInteger)
    storage_key: Mapped[str | None] = mapped_column(sa.Text)
    storage_backend: Mapped[str | None] = mapped_column(sa.Text)  # NULL = "local" (pre-Phase 6)
    error: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint(_in("state", EXPORT_STATES), name="state_valid"),
        CheckConstraint(_in("scope", EXPORT_SCOPES), name="scope_valid"),
        CheckConstraint(_in("quality", DOWNLOAD_QUALITIES), name="quality_valid"),
        CheckConstraint(
            "(guest_session_id IS NULL) <> (user_id IS NULL)", name="exactly_one_requester"
        ),
        Index("ix_export_job_state_created_at", "state", "created_at"),
        Index("ix_export_job_guest_session_id", "guest_session_id"),
        Index("ix_export_job_event_id", "event_id"),
    )


class FaceSuppression(Base):
    """A rectangle on one photo where the photographer removed a person's face data.

    Re-indexing (toggling face search, un-archiving, a new model) skips any detected face that
    overlaps one of these boxes, so a removal request stays honoured. It is only a box on a photo
    that already exists - no vector, no template, nothing that could identify anyone.
    """

    __tablename__ = "face_suppression"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    box_x: Mapped[int] = mapped_column(sa.Integer)
    box_y: Mapped[int] = mapped_column(sa.Integer)
    box_w: Mapped[int] = mapped_column(sa.Integer)
    box_h: Mapped[int] = mapped_column(sa.Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        CheckConstraint("box_w > 0 AND box_h > 0", name="box_positive"),
        Index("ix_face_suppression_asset_id", "asset_id"),
    )


class UploadSession(Base):
    """One browser upload of one file into private STAGING storage, before anything is committed.

    Direct uploads never write a canonical key: the browser can only reach `staging_key`, through
    URLs that are signed for exact length and type. Finalization (server side) verifies the staged
    bytes, copies them to a server-only canonical key and only then creates the asset. The bytes the
    session may use are RESERVED against the workspace quota until it is verified, canceled or expires.
    """

    __tablename__ = "upload_session"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    album_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    # normalised "A/B" folder hint from a browser folder import; the server maps it to real folders
    folder_path: Mapped[str | None] = mapped_column(sa.Text)
    idempotency_key: Mapped[str] = mapped_column(sa.Text)
    request_hash: Mapped[str] = mapped_column(sa.Text)  # same key + other payload = rejected
    display_filename: Mapped[str] = mapped_column(sa.Text)  # display only, never a path
    declared_size: Mapped[int] = mapped_column(sa.BigInteger)
    declared_content_type: Mapped[str] = mapped_column(sa.Text)
    declared_sha256: Mapped[str | None] = mapped_column(sa.Text)  # client hint, never trusted
    mode: Mapped[str] = mapped_column(sa.Text)
    provider: Mapped[str] = mapped_column(sa.Text)
    bucket: Mapped[str | None] = mapped_column(sa.Text)
    staging_key: Mapped[str] = mapped_column(sa.Text)
    upload_id: Mapped[str | None] = mapped_column(sa.Text)  # multipart upload id (server-known)
    part_size: Mapped[int | None] = mapped_column(sa.Integer)
    part_count: Mapped[int | None] = mapped_column(sa.Integer)
    state: Mapped[str] = mapped_column(sa.Text, server_default="created")
    reserved_bytes: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    failure_code: Mapped[str | None] = mapped_column(sa.Text)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    finalized_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["asset_id"], ["media_asset.id"], ondelete="SET NULL"),
        UniqueConstraint("staging_key"),
        UniqueConstraint(
            "event_id", "created_by", "idempotency_key", name="uq_upload_session_idempotency"
        ),
        CheckConstraint(_in("state", UPLOAD_STATES), name="state_valid"),
        CheckConstraint(_in("mode", UPLOAD_MODES), name="mode_valid"),
        CheckConstraint("declared_size > 0", name="declared_size_positive"),
        CheckConstraint("reserved_bytes >= 0", name="reserved_non_negative"),
        # a settled session holds no reservation: the database keeps the books honest
        CheckConstraint(
            f"state IN ({', '.join(repr(v) for v in UPLOAD_ACTIVE_STATES)}) OR reserved_bytes = 0",
            name="settled_holds_no_reservation",
        ),
        CheckConstraint(
            "mode <> 'multipart' OR (part_size IS NOT NULL AND part_count IS NOT NULL)",
            name="multipart_has_parts",
        ),
        Index("ix_upload_session_state_expires_at", "state", "expires_at"),
        Index("ix_upload_session_event_id_created_at", "event_id", "created_at"),
        Index("ix_upload_session_org_id_state", "org_id", "state"),
    )


class UsageLedger(Base):
    """Append-only audit of quota movements. (session, entry) is unique, so a retry or a lost
    response can never reserve, commit or release the same upload twice. The live numbers are
    computed from real rows (see app.usage); the ledger lets `reconcile` prove they agree."""

    __tablename__ = "usage_ledger"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("upload_session.id", ondelete="SET NULL")
    )
    entry: Mapped[str] = mapped_column(sa.Text)
    bytes: Mapped[int] = mapped_column(sa.BigInteger)
    reason: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("session_id", "entry", name="uq_usage_ledger_session_entry"),
        CheckConstraint(_in("entry", LEDGER_ENTRIES), name="entry_valid"),
        CheckConstraint("bytes >= 0", name="bytes_non_negative"),
        Index("ix_usage_ledger_org_id_created_at", "org_id", "created_at"),
    )


class StorageMigration(Base):
    """A planned/running move of stored objects from one provider to another, with checkpoints.
    Nothing is switched until every object is copied AND its digest verified; the source is never
    deleted by a migration."""

    __tablename__ = "storage_migration"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)  # NULL = the whole workspace
    source_backend: Mapped[str] = mapped_column(sa.Text)
    dest_backend: Mapped[str] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="planned")
    object_count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    byte_count: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("state", MIGRATION_STATES), name="state_valid"),
        CheckConstraint("source_backend <> dest_backend", name="different_providers"),
        Index("ix_storage_migration_org_id", "org_id"),
    )


class StorageMigrationItem(Base):
    __tablename__ = "storage_migration_item"
    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    migration_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("storage_migration.id", ondelete="CASCADE")
    )
    storage_object_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("storage_object.id", ondelete="SET NULL")
    )
    src_backend: Mapped[str] = mapped_column(sa.Text)
    src_key: Mapped[str] = mapped_column(sa.Text)
    src_bucket: Mapped[str | None] = mapped_column(sa.Text)
    dst_key: Mapped[str] = mapped_column(sa.Text)
    expected_sha256: Mapped[str] = mapped_column(sa.Text)
    expected_bytes: Mapped[int] = mapped_column(sa.BigInteger)
    state: Mapped[str] = mapped_column(sa.Text, server_default="pending")
    attempts: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(sa.Text)
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint(
            "migration_id", "storage_object_id", name="uq_storage_migration_item_object"
        ),
        CheckConstraint(_in("state", MIGRATION_ITEM_STATES), name="state_valid"),
        Index("ix_storage_migration_item_migration_id_state", "migration_id", "state"),
    )


class RateLimitCounter(Base):
    """Phase 7: one fixed window of one rate-limit bucket. Shared by every API process because it
    lives in PostgreSQL; the bucket key is an HMAC, so no e-mail address or IP is stored."""

    __tablename__ = "rate_limit_counter"
    bucket: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    window_idx: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True)
    hits: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (Index("ix_rate_limit_counter_expires_at", "expires_at"),)


class RegisterApplied(Base):
    """Phase 7 (D8): which records of the external deletion/revocation register this database has
    already reconciled. A database restored from an older backup lacks the newer ids, which is
    exactly how the application notices that it must reconcile before guests may enter."""

    __tablename__ = "register_applied"
    record_id: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    applied_at: Mapped[datetime] = created()


# ---- Phase 14: outgoing e-mail, guest removal requests, event-local alerts -------------------------
MESSAGE_STATES = ("queued", "sending", "sent", "failed")
MESSAGE_CHANNELS = ("email", "sms", "whatsapp", "push")
REMOVAL_STATES = ("open", "hidden", "trashed", "dismissed")
SUBSCRIPTION_STATES = ("pending", "active")
PRIVACY_KINDS = ("remove_face", "delete_data", "copy", "other")
PRIVACY_STATES = ("unconfirmed", "open", "done", "declined")
MAX_PRIVACY_MESSAGE_CHARS = 1000
MAX_REMOVAL_REASON_CHARS = 300


class OutboundMessage(Base):
    """One e-mail waiting to be sent (or already sent). Requests only *enqueue*; the worker delivers,
    so a slow or broken mail server can never slow a request down or lose a message. The body (which
    may carry a one-time link) is wiped as soon as the message is sent or given up, and the row is
    removed a couple of weeks later. Only a failure CODE is kept, never the server's own text."""

    __tablename__ = "outbound_message"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE")
    )
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("event.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(sa.Text)  # e.g. "team.invitation", "guest.alert"
    # 22.3: e-mail uses to_email; SMS and WhatsApp use to_phone; push uses one of the two links below
    channel: Mapped[str] = mapped_column(sa.Text, server_default="email")
    to_email: Mapped[str | None] = mapped_column(sa.Text)
    to_phone: Mapped[str | None] = mapped_column(sa.Text)
    purpose: Mapped[str | None] = mapped_column(sa.Text)  # which approved WhatsApp template
    params: Mapped[dict | None] = mapped_column(JSONB)  # that template's values; wiped with the body
    push_subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("push_subscription.id", ondelete="CASCADE")
    )
    guest_subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("guest_subscription.id", ondelete="CASCADE")
    )
    provider_message_id: Mapped[str | None] = mapped_column(sa.Text)
    delivery: Mapped[str | None] = mapped_column(sa.Text)  # what the provider reported back
    delivery_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    subject: Mapped[str] = mapped_column(sa.Text)
    # plain text; the HTML part is derived from it when the message is sent
    body: Mapped[str | None] = mapped_column(sa.Text)
    unsubscribe_url: Mapped[str | None] = mapped_column(sa.Text)  # guest mails only
    state: Mapped[str] = mapped_column(sa.Text, server_default="queued")
    attempts: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = created()
    leased_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(sa.Text)
    dedupe_key: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(_in("state", MESSAGE_STATES), name="state_valid"),
        CheckConstraint(_in("channel", MESSAGE_CHANNELS), name="channel_valid"),
        CheckConstraint(
            "(channel = 'email' AND to_email IS NOT NULL) OR "
            "(channel IN ('sms', 'whatsapp') AND to_phone IS NOT NULL) OR "
            "(channel = 'push' AND (push_subscription_id IS NOT NULL OR guest_subscription_id IS NOT NULL))",
            name="has_destination",
        ),
        Index("ix_outbound_message_provider_message_id", "provider_message_id"),
        Index("ix_outbound_message_state_next_attempt_at", "state", "next_attempt_at"),
        Index("ix_outbound_message_org_id_kind_created_at", "org_id", "kind", "created_at"),
        Index(
            "uq_outbound_message_dedupe_key_pending",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL AND state IN ('queued', 'sending')"),
        ),
    )


class MessageSuppression(Base):
    """22.3: an address or number that must not be written to again (it bounced, complained or said
    stop). Only a keyed hash and a masked hint are kept."""

    __tablename__ = "message_suppression"
    id: Mapped[uuid.UUID] = pk()
    channel: Mapped[str] = mapped_column(sa.Text)
    address_hash: Mapped[str] = mapped_column(sa.Text)
    hint: Mapped[str] = mapped_column(sa.Text)
    reason: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("channel", MESSAGE_CHANNELS), name="channel_valid"),
        UniqueConstraint("channel", "address_hash", name="uq_message_suppression_channel_address_hash"),
    )


class MessageUsage(Base):
    """22.3: charged messages (SMS, WhatsApp) a workspace queued in one calendar month."""

    __tablename__ = "message_usage"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[date] = mapped_column(sa.Date, primary_key=True)
    channel: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))


class PushSubscription(Base):
    """22.3: one browser of a signed-in person that asked for push notifications."""

    __tablename__ = "push_subscription"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("app_user.id", ondelete="CASCADE"))
    endpoint: Mapped[str] = mapped_column(sa.Text)
    p256dh: Mapped[str] = mapped_column(sa.Text)
    auth: Mapped[str] = mapped_column(sa.Text)
    label: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("endpoint", name="uq_push_subscription_endpoint"),
        Index("ix_push_subscription_user_id", "user_id"),
    )


class PhotoRemovalRequest(Base):
    """A guest asking the photographer to remove one photo (P11-1). Nothing about the guest is kept
    except the anonymous session that sent it (so one guest cannot flood a photo); the session link
    is cleared when that session is purged. The photographer decides; nothing is hidden automatically."""

    __tablename__ = "photo_removal_request"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    guest_session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("guest_session.id", ondelete="SET NULL")
    )
    reason: Mapped[str | None] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="open")
    created_at: Mapped[datetime] = created()
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["asset_id", "event_id"],
            ["media_asset.id", "media_asset.event_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint(_in("state", REMOVAL_STATES), name="state_valid"),
        CheckConstraint(
            f"reason IS NULL OR length(reason) <= {MAX_REMOVAL_REASON_CHARS}", name="reason_length"
        ),
        Index("ix_photo_removal_request_event_id_state", "event_id", "state"),
        Index(
            "uq_photo_removal_request_open_per_session",
            "asset_id",
            "guest_session_id",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
    )


class GuestSubscription(Base):
    """A guest's optional "tell me when more photos are added" for ONE event, through ONE link (Phase
    14). Only the address is kept - no name, no face data, no selfie - and only for this event: it is
    deleted when the guest unsubscribes, when the link is revoked or replaced, when the event is
    archived and with the event. Never read by anything outside this event. `notified_count` is the
    number of photos this link could see at the last alert (a count, not a timestamp, because photos
    become visible when processing ends, not when they are uploaded)."""

    __tablename__ = "guest_subscription"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("access_grant.id", ondelete="CASCADE")
    )
    # 22.3: an alert goes to an e-mail address (confirmed by mail) or to one browser (push)
    email: Mapped[str | None] = mapped_column(sa.Text)
    push_endpoint: Mapped[str | None] = mapped_column(sa.Text)
    push_p256dh: Mapped[str | None] = mapped_column(sa.Text)
    push_auth: Mapped[str | None] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="pending")
    created_at: Mapped[datetime] = created()
    confirmed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    notified_count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    seen_count: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    seen_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_notified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    alerts_sent: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint(_in("state", SUBSCRIPTION_STATES), name="state_valid"),
        CheckConstraint("email IS NOT NULL OR push_endpoint IS NOT NULL", name="has_destination"),
        Index(
            "uq_guest_subscription_event_id_push_endpoint", "event_id", "push_endpoint", unique=True,
            postgresql_where=text("push_endpoint IS NOT NULL"),
        ),
        Index(
            "uq_guest_subscription_event_id_email", "event_id", sa.func.lower(email), unique=True
        ),
        Index("ix_guest_subscription_grant_id", "grant_id"),
        Index("ix_guest_subscription_state_created_at", "state", "created_at"),
    )


class PrivacyRequest(Base):
    """A guest asking the studio about their own data (22.2), confirmed by a link sent to their
    address. The studio decides and answers. `faces` lists the faces their selfie search matched when
    they asked (photo and face ids only) so the studio can remove that face data in one step. The
    address is deleted a while after the answer."""

    __tablename__ = "privacy_request"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    kind: Mapped[str] = mapped_column(sa.Text)
    email: Mapped[str | None] = mapped_column(sa.Text)
    message: Mapped[str | None] = mapped_column(sa.Text)
    faces: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    state: Mapped[str] = mapped_column(sa.Text, server_default="unconfirmed")
    created_at: Mapped[datetime] = created()
    confirmed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    resolution: Mapped[str | None] = mapped_column(sa.Text)
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint(_in("kind", PRIVACY_KINDS), name="kind_valid"),
        CheckConstraint(_in("state", PRIVACY_STATES), name="state_valid"),
        CheckConstraint(
            f"message IS NULL OR length(message) <= {MAX_PRIVACY_MESSAGE_CHARS}",
            name="message_length",
        ),
        Index("ix_privacy_request_org_id_state", "org_id", "state"),
    )


class GalleryDesign(Base):
    """Phase 15: how an event's guest gallery looks, as a draft and a published snapshot.

    Guests only ever read `published` (or the built-in default when it is NULL, which is exactly the
    look every gallery had before this table existed). Editing changes `draft` only; publishing copies
    it over `published` and keeps the old one in `previous` so one step can be undone. The JSON is
    validated by `app.gallery_design.DesignConfig` (allow-listed values, no free HTML or CSS)."""

    __tablename__ = "gallery_design"
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    draft: Mapped[dict | None] = mapped_column(JSONB)
    published: Mapped[dict | None] = mapped_column(JSONB)
    previous: Mapped[dict | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    draft_updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    draft_updated_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
    )


class Collection(Base):
    """Phase 15: a named set of photos that can span albums. `manual` = the photographer picks the
    photos; `tag` = every photo carrying `tag` (the tag itself is never shown to guests). A *private*
    collection's photos are visible only through a link made for that collection (see
    `app.collections`)."""

    __tablename__ = "collection"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    title: Mapped[str] = mapped_column(sa.Text)
    description: Mapped[str | None] = mapped_column(sa.Text)
    kind: Mapped[str] = mapped_column(sa.Text, server_default="manual")
    tag: Mapped[str | None] = mapped_column(sa.Text)
    private: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    position: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    cover_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("media_asset.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "event_id", name="uq_collection_id_event_id"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(_in("kind", COLLECTION_KINDS), name="kind_valid"),
        CheckConstraint("(kind = 'tag') = (tag IS NOT NULL)", name="tag_matches_kind"),
        CheckConstraint(
            f"tag IS NULL OR length(tag) BETWEEN 1 AND {MAX_TAG_CHARS}", name="tag_length"
        ),
        Index("ix_collection_event_id_position", "event_id", "position"),
    )


class CollectionItem(Base):
    """A photo the photographer put in a manual collection (tag collections have no rows)."""

    __tablename__ = "collection_item"
    collection_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "event_id"],
            ["collection.id", "collection.event_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        Index("ix_collection_item_asset_id", "asset_id"),
    )


PROOF_STATES = ("open", "submitted", "approved")
PROOF_CHOICES = ("selected", "maybe", "rejected")
MAX_PROOF_NOTE = 500


class Proofing(Base):
    """Phase 16: a client photo selection round for one event (or one album / collection of it).
    Every invited client gets their own link and their own selection (`ProofClient`)."""

    __tablename__ = "proofing"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    title: Mapped[str] = mapped_column(sa.Text)
    instructions: Mapped[str | None] = mapped_column(sa.Text)
    # the photos the clients may choose from: the whole event, or one album, or one collection
    album_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    collection_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    min_select: Mapped[int | None] = mapped_column(sa.Integer)
    max_select: Mapped[int | None] = mapped_column(sa.Integer)
    deadline_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # applied to every client link made for this proofing
    can_download: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    download_quality: Mapped[str] = mapped_column(sa.Text, server_default="web")
    link_expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    # 22.3: remind clients by message as the deadline nears, only if the studio asked for it
    auto_remind: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    deadline_notice_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        # no ondelete on the two scope keys: an album or collection that a proofing uses cannot be
        # deleted behind its back (the delete endpoints answer 409 first)
        ForeignKeyConstraint(["album_id", "event_id"], ["album.id", "album.event_id"]),
        ForeignKeyConstraint(
            ["collection_id", "event_id"], ["collection.id", "collection.event_id"]
        ),
        UniqueConstraint("id", "event_id", name="uq_proofing_id_event_id"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("album_id IS NULL OR collection_id IS NULL", name="one_scope"),
        CheckConstraint("min_select IS NULL OR min_select >= 1", name="min_positive"),
        CheckConstraint("max_select IS NULL OR max_select >= 1", name="max_positive"),
        CheckConstraint(
            "min_select IS NULL OR max_select IS NULL OR min_select <= max_select",
            name="min_le_max",
        ),
        CheckConstraint(_in("download_quality", DOWNLOAD_QUALITIES), name="download_quality_valid"),
        Index("ix_proofing_event_id", "event_id"),
    )


class ProofClient(Base):
    """One invited client of a proofing. The client, not the link, owns the selection: replacing a
    lost link repoints `grant_id`, so nothing the client chose is lost."""

    __tablename__ = "proof_client"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    proofing_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    # 22.7: a second person on someone else's selection (a couple, a family): same marks, same state
    joint_with: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("proof_client.id", ondelete="CASCADE"))
    email: Mapped[str | None] = mapped_column(sa.Text)  # used only when the studio sends the link
    phone: Mapped[str | None] = mapped_column(sa.Text)  # 22.3: the same, for SMS and WhatsApp
    reminded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    grant_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("access_grant.id", ondelete="SET NULL")
    )
    state: Mapped[str] = mapped_column(sa.Text, server_default="open")
    round: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    opened_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reopened_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reopen_note: Mapped[str | None] = mapped_column(sa.Text)
    client_note: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["proofing_id", "event_id"],
            ["proofing.id", "proofing.event_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("id", "event_id", name="uq_proof_client_id_event_id"),
        UniqueConstraint("grant_id"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("state", PROOF_STATES), name="state_valid"),
        CheckConstraint("round >= 1", name="round_positive"),
        Index("ix_proof_client_proofing_id", "proofing_id"),
    )


class ProofSelection(Base):
    """What one client decided about one photo. Keyed by the photo's id (never its file name), so a
    rename or a re-upload cannot silently detach an approval."""

    __tablename__ = "proof_selection"
    client_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    choice: Mapped[str | None] = mapped_column(sa.Text)
    favorite: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    note: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["client_id", "event_id"],
            ["proof_client.id", "proof_client.event_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["asset_id", "event_id"], ["media_asset.id", "media_asset.event_id"], ondelete="CASCADE"
        ),
        CheckConstraint("choice IS NULL OR " + _in("choice", PROOF_CHOICES), name="choice_valid"),
        CheckConstraint(
            f"note IS NULL OR length(note) BETWEEN 1 AND {MAX_PROOF_NOTE}", name="note_length"
        ),
        CheckConstraint(
            "choice IS NOT NULL OR favorite OR note IS NOT NULL", name="carries_something"
        ),
        Index("ix_proof_selection_client_choice", "client_id", "choice"),
        Index("ix_proof_selection_asset_id", "asset_id"),
    )


class ProofSubmission(Base):
    """The frozen record of one submitted selection: which photos (by id, with the file name they had
    then) and the client's note. The review page compares it with the live photos."""

    __tablename__ = "proof_submission"
    id: Mapped[uuid.UUID] = pk()
    client_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    round: Mapped[int] = mapped_column(sa.Integer)
    submitted_at: Mapped[datetime] = created()
    selected_count: Mapped[int] = mapped_column(sa.Integer)
    snapshot: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    client_note: Mapped[str | None] = mapped_column(sa.Text)
    resolution: Mapped[str | None] = mapped_column(sa.Text)  # approved | reopened
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["client_id", "event_id"],
            ["proof_client.id", "proof_client.event_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("client_id", "round", name="uq_proof_submission_client_id_round"),
        CheckConstraint(
            "resolution IS NULL OR resolution IN ('approved', 'reopened')",
            name="resolution_valid",
        ),
    )


# ---- Phase 17: digital invitations and RSVP -----------------------------------------------------
RSVP_ANSWERS = ("yes", "maybe", "no")
RSVP_EMAIL_STATES = ("none", "pending", "active")
MAX_RSVP_NAME = 100
MAX_RSVP_NOTE = 300
MAX_RSVPS_PER_INVITATION = 2000


class Invitation(Base):
    """Phase 17: an event's digital invitation. One row per event. The invitation's own link is
    *derived* (an HMAC of the event id and `link_version`, see `app.invitations`), so no secret is
    stored and "Replace link" just raises `link_version`. Guests read only `published`, and only while
    `live`; the RSVP rules (deadline, capacity, ...) are live columns that apply at once, while the
    look and the texts go through draft -> publish like a gallery design (Phase 15)."""

    __tablename__ = "invitation"
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    draft: Mapped[dict | None] = mapped_column(JSONB)
    published: Mapped[dict | None] = mapped_column(JSONB)
    live: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    version: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    link_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    password_hash: Mapped[str | None] = mapped_column(sa.Text)
    rsvp_enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    rsvp_deadline_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    max_guests_per_reply: Mapped[int] = mapped_column(sa.Integer, server_default=text("4"))
    capacity_total: Mapped[int | None] = mapped_column(sa.Integer)
    remind_days_before: Mapped[int | None] = mapped_column(sa.Integer, server_default=text("2"))
    last_manual_reminder_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    draft_updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    draft_updated_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint("link_version >= 1", name="link_version_positive"),
        CheckConstraint("max_guests_per_reply BETWEEN 1 AND 10", name="max_guests_range"),
        CheckConstraint(
            "capacity_total IS NULL OR capacity_total BETWEEN 1 AND 5000", name="capacity_range"
        ),
        CheckConstraint(
            "remind_days_before IS NULL OR remind_days_before BETWEEN 0 AND 14",
            name="remind_days_range",
        ),
        CheckConstraint("NOT live OR published IS NOT NULL", name="live_needs_published"),
    )


class InvitationGuest(Base):
    """22.7: one person on the host's guest list, with a personal link (derived, not stored: see
    `app.invitation_guests.personal_token`), the plus-ones the host allows them, and what was sent.
    The reply they make through that link is the `RsvpResponse` that points back here."""

    __tablename__ = "invitation_guest"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    email: Mapped[str | None] = mapped_column(sa.Text)
    phone: Mapped[str | None] = mapped_column(sa.Text)
    plus_ones: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    invited_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    invited_via: Mapped[str | None] = mapped_column(sa.Text)
    last_sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["event_id"], ["invitation.event_id"], ondelete="CASCADE"),
        CheckConstraint(f"length(trim(name)) BETWEEN 1 AND {MAX_RSVP_NAME}", name="name_length"),
        CheckConstraint("plus_ones BETWEEN 0 AND 5", name="plus_ones_range"),
        Index("ix_invitation_guest_event_id_created_at", "event_id", "created_at"),
    )


class InvitationReminderLog(Base):
    """22.7: every batch of invitation messages the platform or the host sent: what, how, to how many."""

    __tablename__ = "invitation_reminder_log"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    kind: Mapped[str] = mapped_column(sa.Text)  # invite | reminder (guest list) | manual | auto (replies)
    channel: Mapped[str] = mapped_column(sa.Text)
    sent: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    skipped: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    by_user: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("app_user.id", ondelete="SET NULL"))
    at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(["event_id"], ["invitation.event_id"], ondelete="CASCADE"),
        Index("ix_invitation_reminder_log_event_id_at", "event_id", "at"),
    )


class RsvpResponse(Base):
    """One guest's reply to an invitation. `guests` is the number of people the reply covers
    (including the person replying); only `yes` replies count against the capacity. The e-mail
    address is optional, used only for a confirmation and a reminder, and is deleted by the worker
    14 days after the event (or when the guest unsubscribes or withdraws)."""

    __tablename__ = "rsvp_response"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    attending: Mapped[str] = mapped_column(sa.Text)
    guests: Mapped[int] = mapped_column(sa.Integer)
    note: Mapped[str | None] = mapped_column(sa.Text)
    email: Mapped[str | None] = mapped_column(sa.Text)
    email_state: Mapped[str] = mapped_column(sa.Text, server_default="none")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    email_requested_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # 22.7: the guest-list entry whose personal link this reply came through, and the names of the plus-ones
    guest_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("invitation_guest.id", ondelete="SET NULL"), unique=True)
    companions: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["event_id"], ["invitation.event_id"], ondelete="CASCADE"),
        CheckConstraint(
            f"length(trim(name)) BETWEEN 1 AND {MAX_RSVP_NAME}", name="name_length"
        ),
        CheckConstraint(_in("attending", RSVP_ANSWERS), name="attending_valid"),
        CheckConstraint(
            "(attending = 'no' AND guests = 0) OR (attending <> 'no' AND guests BETWEEN 1 AND 10)",
            name="guests_match_answer",
        ),
        CheckConstraint(
            f"note IS NULL OR length(note) BETWEEN 1 AND {MAX_RSVP_NOTE}", name="note_length"
        ),
        CheckConstraint(_in("email_state", RSVP_EMAIL_STATES), name="email_state_valid"),
        CheckConstraint("(email IS NULL) = (email_state = 'none')", name="email_matches_state"),
        Index("ix_rsvp_response_event_id_created_at", "event_id", "created_at"),
        Index(
            "ix_rsvp_response_email_state",
            "email_state",
            postgresql_where=text("email_state <> 'none'"),
        ),
    )


# ---- Phase 18: analytics and corporate solutions ----------------------------------------------------
# Phase 26: text may sit on any of the nine grid spots, tiled across the picture, or on a soft band
OVERLAY_TEXT_POSITIONS = (
    "tiled",
    "center",
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
    "band",
)
OVERLAY_LOGO_POSITIONS = (
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "center",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
)
OVERLAY_LOGO_SOURCES = ("none", "workspace", "sponsor")
LEAD_STATES = ("pending", "confirmed", "unverified")
LEAD_SOURCES_EVENT = ("card", "gate")
MAX_SPONSORS_PER_EVENT = 6
MAX_SPONSOR_NAME = 80
MAX_LEADS_PER_EVENT = 5000
MAX_LEAD_NAME = 100
MAX_PAUSE_NOTE = 200


class EventMetricDay(Base):
    """A durable daily counter for something that is NOT otherwise kept long enough to be measured
    (today only e-mail delivery outcomes: the outbox deletes finished rows after two weeks). One row
    per event, day and metric - a number, never a person or an address."""

    __tablename__ = "event_metric_day"
    event_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("event.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(sa.Date, primary_key=True)
    metric: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    value: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    __table_args__ = (CheckConstraint("value >= 0", name="value_non_negative"),)


class EventSponsor(Base):
    """A sponsor the host shows on the guest gallery and/or in the photo overlay. The logo is a small
    re-encoded PNG kept in the database (like the workspace logo): no metadata, no external URL."""

    __tablename__ = "event_sponsor"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    url: Mapped[str | None] = mapped_column(sa.Text)
    logo_data: Mapped[bytes | None] = mapped_column(sa.LargeBinary)
    logo_content_type: Mapped[str | None] = mapped_column(sa.Text)
    logo_sha256: Mapped[str | None] = mapped_column(sa.Text)
    sort_order: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    show_in_gallery: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    use_in_overlay: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "event_id", name="uq_event_sponsor_id_event_id"),
        CheckConstraint(
            f"length(trim(name)) BETWEEN 1 AND {MAX_SPONSOR_NAME}", name="name_length"
        ),
        CheckConstraint("url IS NULL OR url LIKE 'https://%'", name="url_https"),
        Index("ix_event_sponsor_event_id_sort_order", "event_id", "sort_order"),
    )


class EventOverlay(Base):
    """How the event's stamp over guest-facing web-size photos looks (text position and strength, an
    optional logo). The text itself stays `event.watermark_text`. A missing row, or one with the
    default values, gives exactly the stamp the platform always made. Originals are never stamped."""

    __tablename__ = "event_overlay"
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    text_position: Mapped[str] = mapped_column(sa.Text, server_default="tiled")
    text_opacity: Mapped[int] = mapped_column(sa.Integer, server_default=text("59"))
    logo_source: Mapped[str] = mapped_column(sa.Text, server_default="none")
    sponsor_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    logo_position: Mapped[str] = mapped_column(sa.Text, server_default="bottom_right")
    logo_opacity: Mapped[int] = mapped_column(sa.Integer, server_default=text("85"))
    logo_scale: Mapped[int] = mapped_column(sa.Integer, server_default=text("18"))
    # Phase 26: distance from the edge, as a percentage of the shorter side; NULL = the automatic margin
    padding: Mapped[int | None] = mapped_column(sa.Integer)
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["sponsor_id", "event_id"],
            ["event_sponsor.id", "event_sponsor.event_id"],
            ondelete="SET NULL (sponsor_id)",
        ),
        CheckConstraint(_in("text_position", OVERLAY_TEXT_POSITIONS), name="text_position_valid"),
        CheckConstraint("text_opacity BETWEEN 10 AND 100", name="text_opacity_range"),
        CheckConstraint(_in("logo_source", OVERLAY_LOGO_SOURCES), name="logo_source_valid"),
        CheckConstraint(_in("logo_position", OVERLAY_LOGO_POSITIONS), name="logo_position_valid"),
        CheckConstraint("logo_opacity BETWEEN 10 AND 100", name="logo_opacity_range"),
        CheckConstraint("logo_scale BETWEEN 8 AND 40", name="logo_scale_range"),
        CheckConstraint("padding IS NULL OR padding BETWEEN 0 AND 15", name="padding_range"),
    )


class EventReportLink(Base):
    """The read-only report link of an event (aggregates only). Like the invitation link it is
    DERIVED (an HMAC of the event id and `link_version`), so nothing secret is stored and
    "Replace link" just raises `link_version`."""

    __tablename__ = "event_report_link"
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    link_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    # 22.7: an optional password and end date, and a summary e-mailed to chosen team members
    password_hash: Mapped[str | None] = mapped_column(sa.Text)
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    schedule: Mapped[str | None] = mapped_column(sa.Text)  # 'weekly' | 'monthly' | None
    recipients: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))  # user ids of team members
    last_sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint("link_version >= 1", name="link_version_positive"),
        CheckConstraint("schedule IN ('weekly','monthly')", name="report_schedule_valid"),
    )


class LeadCapture(Base):
    """The host's optional "hear from us" card for an event's guests (Phase 18). Entering, searching
    and downloading never depend on it. `notice_version` rises whenever anything the guest agrees to
    changes, so every lead records exactly which wording was shown."""

    __tablename__ = "lead_capture"
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    headline: Mapped[str] = mapped_column(sa.Text, server_default="Stay in touch")
    purpose: Mapped[str] = mapped_column(sa.Text, server_default="")
    recipient_label: Mapped[str] = mapped_column(sa.Text, server_default="")
    share_with_sponsor_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    ask_name: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    ask_company: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # Phase 27: ask for name and e-mail before the gallery opens (never for proofing links or previews)
    gate: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    notice_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    updated_at: Mapped[datetime] = created()
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["share_with_sponsor_id", "event_id"],
            ["event_sponsor.id", "event_sponsor.event_id"],
            ondelete="SET NULL (share_with_sponsor_id)",
        ),
        CheckConstraint("length(headline) BETWEEN 1 AND 80", name="headline_length"),
        CheckConstraint("length(purpose) <= 200", name="purpose_length"),
        CheckConstraint("length(recipient_label) <= 80", name="recipient_length"),
        CheckConstraint("notice_version >= 1", name="notice_version_positive"),
    )


class Lead(Base):
    """One guest who ticked the box to be contacted by the host (and, if the host said so on the card,
    a named sponsor). There is NO link to a guest session, a face search or a photo: a lead cannot be
    joined to what anyone looked at. `notice_text` is the exact wording that was shown and ticked."""

    __tablename__ = "lead"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    name: Mapped[str | None] = mapped_column(sa.Text)
    email: Mapped[str] = mapped_column(sa.Text)
    company: Mapped[str | None] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="pending")
    notice_version: Mapped[int] = mapped_column(sa.Integer)
    notice_text: Mapped[str] = mapped_column(sa.Text)
    # Phase 27: `gate` = given to open the gallery; `marketing_ok` = the guest ALSO agreed to be contacted
    source: Mapped[str] = mapped_column(sa.Text, server_default="card")
    marketing_ok: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = created()
    confirmed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"
        ),
        CheckConstraint(_in("state", LEAD_STATES), name="state_valid"),
        CheckConstraint(_in("source", LEAD_SOURCES_EVENT), name="source_valid"),
        CheckConstraint(
            f"name IS NULL OR length(trim(name)) BETWEEN 1 AND {MAX_LEAD_NAME}", name="name_length"
        ),
        CheckConstraint(
            f"company IS NULL OR length(trim(company)) BETWEEN 1 AND {MAX_LEAD_NAME}",
            name="company_length",
        ),
        Index("uq_lead_event_id_email", "event_id", sa.func.lower(email), unique=True),
        Index("ix_lead_event_id_created_at", "event_id", "created_at"),
        Index("ix_lead_state_created_at", "state", "created_at"),
    )


# ---- Phase 19: studio CRM --------------------------------------------------------------------------
# Money is always a whole number of the currency's minor unit (paise, cents, yen). Tax and line discounts
# are basis points (1 bp = 0.01 %). CRM data is the studio's CLIENTS' business data: nothing here ever
# points at a guest session, a face search or a photo.
CRM_CURRENCIES: dict[str, int] = {  # code -> decimals of the minor unit
    "INR": 2, "USD": 2, "EUR": 2, "GBP": 2, "AED": 2, "AUD": 2, "CAD": 2, "SGD": 2,
    "NZD": 2, "ZAR": 2, "CHF": 2, "JPY": 0,
}
CONTACT_KINDS = ("person", "company", "vendor", "freelancer")
LEAD_SOURCES = ("enquiry_form", "manual", "event_guest", "referral", "other", "portfolio")
LEAD_STAGES = ("new", "contacted", "quoted", "won", "lost")
NOTE_KINDS = ("note", "call", "meeting", "follow_up")
CRM_JOB_STATES = ("booked", "completed", "cancelled")
APPOINTMENT_KINDS = ("meeting", "consultation", "shoot", "other")
DOC_KINDS = ("quote", "contract", "invoice")
DOC_STATES = ("draft", "issued", "void")
DOC_DECISIONS = ("accepted", "declined", "agreed")
PAYMENT_METHODS = ("cash", "bank", "upi", "card", "cheque", "other", "online")  # online = a gateway
EXPENSE_CATEGORIES = (
    "travel", "equipment", "accommodation", "food", "software", "marketing", "printing", "fees", "other",
)
EQUIPMENT_CATEGORIES = ("camera", "lens", "light", "audio", "drone", "storage", "support", "other")
EQUIPMENT_STATUSES = ("available", "in_repair", "retired")
TEMPLATE_KINDS = ("contract", "quote_terms", "invoice_terms", "enquiry_reply")
MAX_CRM_LINES = 50


class CrmSettings(Base):
    """One row per workspace: currency, tax default, document numbering and the enquiry link."""

    __tablename__ = "crm_settings"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    currency: Mapped[str] = mapped_column(sa.Text, server_default="INR")
    default_tax_bp: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    payment_terms_days: Mapped[int] = mapped_column(sa.Integer, server_default=text("14"))
    quote_valid_days: Mapped[int] = mapped_column(sa.Integer, server_default=text("30"))
    quote_prefix: Mapped[str] = mapped_column(sa.Text, server_default="Q-")
    contract_prefix: Mapped[str] = mapped_column(sa.Text, server_default="C-")
    invoice_prefix: Mapped[str] = mapped_column(sa.Text, server_default="INV-")
    next_quote: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    next_contract: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    next_invoice: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    payment_instructions: Mapped[str] = mapped_column(sa.Text, server_default="")
    invoice_terms: Mapped[str] = mapped_column(sa.Text, server_default="")
    # the public enquiry form: the link is derived (never stored); Replace link raises the version
    enquiry_enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    enquiry_link_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    # 22.7: the calendar subscription address (a feed calendar apps can poll); "Replace" raises it
    feed_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    feed_enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    feed_invoices: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))  # invoice due dates (no amounts)
    enquiry_notice: Mapped[str] = mapped_column(sa.Text, server_default="")
    enquiry_notice_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("currency", tuple(CRM_CURRENCIES)), name="currency_valid"),
        CheckConstraint("default_tax_bp BETWEEN 0 AND 10000", name="tax_range"),
        CheckConstraint("payment_terms_days BETWEEN 0 AND 365", name="terms_range"),
        CheckConstraint("quote_valid_days BETWEEN 1 AND 365", name="valid_range"),
        CheckConstraint(
            "next_quote >= 1 AND next_contract >= 1 AND next_invoice >= 1", name="counters_positive"
        ),
        CheckConstraint("length(payment_instructions) <= 1000", name="instructions_length"),
        CheckConstraint("length(invoice_terms) <= 2000", name="terms_length"),
        CheckConstraint("length(enquiry_notice) <= 600", name="notice_length"),
        CheckConstraint("enquiry_link_version >= 1", name="link_version_positive"),
        CheckConstraint("enquiry_notice_version >= 1", name="notice_version_positive"),
    )


class Contact(Base):
    """A client, company, vendor or freelancer of the studio (a client's personal data)."""

    __tablename__ = "contact"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.Text, server_default="person")
    name: Mapped[str] = mapped_column(sa.Text)
    company_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    email: Mapped[str | None] = mapped_column(sa.Text)
    phone: Mapped[str | None] = mapped_column(sa.Text)
    address: Mapped[str | None] = mapped_column(sa.Text)
    tax_id: Mapped[str | None] = mapped_column(sa.Text)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    erased_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_contact_id_org_id"),
        ForeignKeyConstraint(
            ["company_id", "org_id"],
            ["contact.id", "contact.org_id"],
            ondelete="SET NULL (company_id)",
        ),
        CheckConstraint(_in("kind", CONTACT_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(name)) BETWEEN 1 AND 120", name="name_length"),
        CheckConstraint("company_id IS NULL OR company_id <> id", name="not_own_company"),
        Index("ix_contact_org_id_name", "org_id", "name"),
    )


class CrmLead(Base):
    """A sales enquiry. Named `crm_lead` so it is never confused with Phase 18's guest `lead`."""

    __tablename__ = "crm_lead"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    email: Mapped[str | None] = mapped_column(sa.Text)
    phone: Mapped[str | None] = mapped_column(sa.Text)
    source: Mapped[str] = mapped_column(sa.Text, server_default="manual")
    source_detail: Mapped[str | None] = mapped_column(sa.Text)
    stage: Mapped[str] = mapped_column(sa.Text, server_default="new")
    event_type: Mapped[str | None] = mapped_column(sa.Text)
    wanted_date: Mapped[date | None] = mapped_column(sa.Date)
    location: Mapped[str | None] = mapped_column(sa.Text)
    budget_minor: Mapped[int | None] = mapped_column(sa.BigInteger)
    message: Mapped[str | None] = mapped_column(sa.Text)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    lost_reason: Mapped[str | None] = mapped_column(sa.Text)
    notice_version: Mapped[int | None] = mapped_column(sa.Integer)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    closed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_crm_lead_id_org_id"),
        ForeignKeyConstraint(
            ["contact_id", "org_id"],
            ["contact.id", "contact.org_id"],
            ondelete="SET NULL (contact_id)",
        ),
        CheckConstraint(_in("source", LEAD_SOURCES), name="source_valid"),
        CheckConstraint(_in("stage", LEAD_STAGES), name="stage_valid"),
        CheckConstraint("length(trim(name)) BETWEEN 1 AND 120", name="name_length"),
        CheckConstraint("budget_minor IS NULL OR budget_minor >= 0", name="budget_non_negative"),
        CheckConstraint(
            "stage <> 'lost' OR (lost_reason IS NOT NULL AND length(trim(lost_reason)) > 0)",
            name="lost_has_reason",
        ),
        Index("ix_crm_lead_org_id_stage", "org_id", "stage"),
    )


class Job(Base):
    """A confirmed photography assignment. `event_id` joins it to the event that delivers it."""

    __tablename__ = "job"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    event_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    name: Mapped[str] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="booked")
    shoot_start: Mapped[date | None] = mapped_column(sa.Date)
    shoot_end: Mapped[date | None] = mapped_column(sa.Date)
    venue: Mapped[str | None] = mapped_column(sa.Text)
    delivery_due: Mapped[date | None] = mapped_column(sa.Date)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_job_id_org_id"),
        UniqueConstraint("event_id", name="uq_job_event_id"),
        ForeignKeyConstraint(["contact_id", "org_id"], ["contact.id", "contact.org_id"]),
        ForeignKeyConstraint(
            ["lead_id", "org_id"],
            ["crm_lead.id", "crm_lead.org_id"],
            ondelete="SET NULL (lead_id)",
        ),
        ForeignKeyConstraint(
            ["event_id", "org_id"],
            ["event.id", "event.org_id"],
            ondelete="SET NULL (event_id)",
        ),
        CheckConstraint(_in("state", CRM_JOB_STATES), name="state_valid"),
        CheckConstraint("length(trim(name)) BETWEEN 1 AND 160", name="name_length"),
        CheckConstraint(
            "shoot_start IS NULL OR shoot_end IS NULL OR shoot_end >= shoot_start",
            name="shoot_order",
        ),
        Index("ix_job_org_id_shoot_start", "org_id", "shoot_start"),
    )


class JobAssignment(Base):
    """Who works a job: a workspace member (user_id) or a freelancer without a login (contact_id)."""

    __tablename__ = "job_assignment"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="CASCADE")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    role_label: Mapped[str] = mapped_column(sa.Text, server_default="Photographer")
    fee_minor: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(["job_id", "org_id"], ["job.id", "job.org_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["contact_id", "org_id"], ["contact.id", "contact.org_id"]),
        CheckConstraint("(user_id IS NULL) <> (contact_id IS NULL)", name="one_person"),
        CheckConstraint("fee_minor >= 0", name="fee_non_negative"),
        CheckConstraint("length(trim(role_label)) BETWEEN 1 AND 60", name="role_length"),
        Index(
            "uq_job_assignment_job_user",
            "job_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "uq_job_assignment_job_contact",
            "job_id",
            "contact_id",
            unique=True,
            postgresql_where=text("contact_id IS NOT NULL"),
        ),
    )


class CrmNote(Base):
    """A note, call or meeting log, or a follow-up (a note with a due time), on a lead, contact or job."""

    __tablename__ = "crm_note"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    job_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    kind: Mapped[str] = mapped_column(sa.Text, server_default="note")
    body: Mapped[str] = mapped_column(sa.Text)
    due_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    notified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["lead_id", "org_id"], ["crm_lead.id", "crm_lead.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["contact_id", "org_id"], ["contact.id", "contact.org_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["job_id", "org_id"], ["job.id", "job.org_id"], ondelete="CASCADE"),
        CheckConstraint(_in("kind", NOTE_KINDS), name="kind_valid"),
        CheckConstraint(
            "(lead_id IS NOT NULL)::int + (contact_id IS NOT NULL)::int + (job_id IS NOT NULL)::int = 1",
            name="one_subject",
        ),
        CheckConstraint("length(trim(body)) BETWEEN 1 AND 2000", name="body_length"),
        CheckConstraint("kind = 'follow_up' OR due_at IS NULL", name="due_only_follow_up"),
        Index("ix_crm_note_org_id_created_at", "org_id", "created_at"),
        Index(
            "ix_crm_note_due",
            "org_id",
            "due_at",
            postgresql_where=text("kind = 'follow_up' AND done_at IS NULL"),
        ),
    )


class Appointment(Base):
    __tablename__ = "appointment"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(sa.Text)
    kind: Mapped[str] = mapped_column(sa.Text, server_default="meeting")
    starts_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    tz: Mapped[str] = mapped_column(sa.Text, server_default="UTC")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    job_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    location: Mapped[str | None] = mapped_column(sa.Text)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["contact_id", "org_id"],
            ["contact.id", "contact.org_id"],
            ondelete="SET NULL (contact_id)",
        ),
        ForeignKeyConstraint(
            ["job_id", "org_id"], ["job.id", "job.org_id"], ondelete="SET NULL (job_id)"
        ),
        ForeignKeyConstraint(
            ["lead_id", "org_id"],
            ["crm_lead.id", "crm_lead.org_id"],
            ondelete="SET NULL (lead_id)",
        ),
        CheckConstraint(_in("kind", APPOINTMENT_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(title)) BETWEEN 1 AND 160", name="title_length"),
        CheckConstraint("ends_at >= starts_at", name="time_order"),
        Index("ix_appointment_org_id_starts_at", "org_id", "starts_at"),
    )


class CrmPackage(Base):
    """A priced package (a named set of lines) the studio offers; copied into a quotation."""

    __tablename__ = "crm_package"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(sa.Text)
    description: Mapped[str | None] = mapped_column(sa.Text)
    lines: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint("length(trim(name)) BETWEEN 1 AND 120", name="name_length"),
        Index("ix_crm_package_org_id", "org_id"),
    )


class CrmTemplate(Base):
    """A reusable business text (contract, terms, reply). `{{variables}}` come from a fixed list."""

    __tablename__ = "crm_template"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.Text)
    name: Mapped[str] = mapped_column(sa.Text)
    body: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("kind", TEMPLATE_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(name)) BETWEEN 1 AND 120", name="name_length"),
        CheckConstraint("length(body) BETWEEN 1 AND 8000", name="body_length"),
        Index("ix_crm_template_org_id_kind", "org_id", "kind"),
    )


class CrmDoc(Base):
    """A quotation, contract or invoice. A draft can be edited; an issued document is frozen (void it
    and issue a new one). Invoice "paid / part paid / overdue" is derived from payments, never stored."""

    __tablename__ = "crm_doc"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="draft")
    number: Mapped[str | None] = mapped_column(sa.Text)
    title: Mapped[str] = mapped_column(sa.Text)
    contact_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    job_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    source_doc_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    currency: Mapped[str] = mapped_column(sa.Text)
    lines: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    subtotal_minor: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    tax_minor: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    total_minor: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    body: Mapped[str] = mapped_column(sa.Text, server_default="")
    payment_instructions: Mapped[str] = mapped_column(sa.Text, server_default="")
    client_snapshot: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    issued_on: Mapped[date | None] = mapped_column(sa.Date)
    due_on: Mapped[date | None] = mapped_column(sa.Date)  # invoice due date / quotation valid until
    link_version: Mapped[int] = mapped_column(sa.Integer, server_default=text("1"))
    # 22.7: an optional password and end date for the client's link (the link alone opens it otherwise)
    link_password_hash: Mapped[str | None] = mapped_column(sa.Text)
    link_expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    viewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    decision: Mapped[str | None] = mapped_column(sa.Text)
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    decided_name: Mapped[str | None] = mapped_column(sa.Text)
    decision_note: Mapped[str | None] = mapped_column(sa.Text)
    text_sha256: Mapped[str | None] = mapped_column(sa.Text)
    voided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(sa.Text)
    overdue_notified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_crm_doc_id_org_id"),
        ForeignKeyConstraint(["contact_id", "org_id"], ["contact.id", "contact.org_id"]),
        ForeignKeyConstraint(
            ["job_id", "org_id"], ["job.id", "job.org_id"], ondelete="SET NULL (job_id)"
        ),
        ForeignKeyConstraint(
            ["lead_id", "org_id"],
            ["crm_lead.id", "crm_lead.org_id"],
            ondelete="SET NULL (lead_id)",
        ),
        ForeignKeyConstraint(
            ["source_doc_id", "org_id"],
            ["crm_doc.id", "crm_doc.org_id"],
            ondelete="SET NULL (source_doc_id)",
        ),
        CheckConstraint(_in("kind", DOC_KINDS), name="kind_valid"),
        CheckConstraint(_in("state", DOC_STATES), name="state_valid"),
        CheckConstraint(
            "decision IS NULL OR " + _in("decision", DOC_DECISIONS), name="decision_valid"
        ),
        CheckConstraint(_in("currency", tuple(CRM_CURRENCIES)), name="currency_valid"),
        CheckConstraint("length(trim(title)) BETWEEN 1 AND 160", name="title_length"),
        CheckConstraint("(state = 'draft') = (number IS NULL)", name="number_iff_issued"),
        CheckConstraint("total_minor >= 0", name="total_non_negative"),
        CheckConstraint("total_minor = subtotal_minor + tax_minor", name="total_adds_up"),
        CheckConstraint("link_version >= 1", name="link_version_positive"),
        Index(
            "uq_crm_doc_org_id_kind_number",
            "org_id",
            "kind",
            "number",
            unique=True,
            postgresql_where=text("number IS NOT NULL"),
        ),
        Index("ix_crm_doc_org_id_kind_state", "org_id", "kind", "state"),
        Index("ix_crm_doc_contact_id", "contact_id"),
    )


class Payment(Base):
    """Money recorded against an invoice by hand. A refund is a negative amount. No gateway."""

    __tablename__ = "payment"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    invoice_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    amount_minor: Mapped[int] = mapped_column(sa.BigInteger)
    method: Mapped[str] = mapped_column(sa.Text, server_default="bank")
    received_on: Mapped[date] = mapped_column(sa.Date)
    reference: Mapped[str | None] = mapped_column(sa.Text)
    note: Mapped[str | None] = mapped_column(sa.Text)
    # set only for money that went through the studio's payment gateway (payment or refund id)
    gateway_ref: Mapped[str | None] = mapped_column(sa.Text)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("org_id", "gateway_ref", name="uq_payment_org_id_gateway_ref"),
        ForeignKeyConstraint(
            ["invoice_id", "org_id"], ["crm_doc.id", "crm_doc.org_id"]
        ),
        ForeignKeyConstraint(["org_id"], ["organization.id"], ondelete="CASCADE"),
        CheckConstraint("amount_minor <> 0", name="amount_not_zero"),
        CheckConstraint(_in("method", PAYMENT_METHODS), name="method_valid"),
        Index("ix_payment_org_id_received_on", "org_id", "received_on"),
        Index("ix_payment_invoice_id", "invoice_id"),
    )


class ExpenseReceipt(Base):
    """22.7: the receipt or bill for one expense (a photo or a PDF, at most 3 MB), kept in the database
    beside the expense so it is backed up, erased and exported with it."""

    __tablename__ = "expense_receipt"
    expense_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("expense.id", ondelete="CASCADE"), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(sa.Text)
    content_type: Mapped[str] = mapped_column(sa.Text)
    size: Mapped[int] = mapped_column(sa.Integer)
    data: Mapped[bytes] = mapped_column(sa.LargeBinary)
    created_at: Mapped[datetime] = created()


class Expense(Base):
    __tablename__ = "expense"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    category: Mapped[str] = mapped_column(sa.Text, server_default="other")
    description: Mapped[str] = mapped_column(sa.Text)
    amount_minor: Mapped[int] = mapped_column(sa.BigInteger)
    incurred_on: Mapped[date] = mapped_column(sa.Date)
    billable: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "org_id"], ["job.id", "job.org_id"], ondelete="SET NULL (job_id)"
        ),
        ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["contact.id", "contact.org_id"],
            ondelete="SET NULL (vendor_id)",
        ),
        CheckConstraint(_in("category", EXPENSE_CATEGORIES), name="category_valid"),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        CheckConstraint("length(trim(description)) BETWEEN 1 AND 200", name="description_length"),
        Index("ix_expense_org_id_incurred_on", "org_id", "incurred_on"),
    )


class Equipment(Base):
    __tablename__ = "equipment"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(sa.Text)
    category: Mapped[str] = mapped_column(sa.Text, server_default="camera")
    make_model: Mapped[str | None] = mapped_column(sa.Text)
    serial: Mapped[str | None] = mapped_column(sa.Text)
    purchased_on: Mapped[date | None] = mapped_column(sa.Date)
    cost_minor: Mapped[int | None] = mapped_column(sa.BigInteger)
    status: Mapped[str] = mapped_column(sa.Text, server_default="available")
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_equipment_id_org_id"),
        CheckConstraint(_in("category", EQUIPMENT_CATEGORIES), name="category_valid"),
        CheckConstraint(_in("status", EQUIPMENT_STATUSES), name="status_valid"),
        CheckConstraint("length(trim(name)) BETWEEN 1 AND 120", name="name_length"),
        CheckConstraint("cost_minor IS NULL OR cost_minor >= 0", name="cost_non_negative"),
        Index("ix_equipment_org_id", "org_id"),
    )


class EquipmentBooking(Base):
    """Equipment reserved for a job over a date range. Overlaps are refused by the API under a lock
    on the equipment row (a range-exclusion constraint would need an extension)."""

    __tablename__ = "equipment_booking"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    equipment_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    date_from: Mapped[date] = mapped_column(sa.Date)
    date_to: Mapped[date] = mapped_column(sa.Date)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        ForeignKeyConstraint(
            ["equipment_id", "org_id"],
            ["equipment.id", "equipment.org_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["job_id", "org_id"], ["job.id", "job.org_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["org_id"], ["organization.id"], ondelete="CASCADE"),
        CheckConstraint("date_to >= date_from", name="range_order"),
        Index("ix_equipment_booking_equipment_id", "equipment_id", "date_from"),
    )


class DesktopPairing(Base):
    """A one-time code a photographer reads from the portal to link a computer (Phase 20). Only the
    SHA-256 of the code is stored; it is shown once and expires within minutes."""

    __tablename__ = "desktop_pairing"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    code_hash: Mapped[str] = mapped_column(sa.Text)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("code_hash", name="uq_desktop_pairing_code_hash"),
        ForeignKeyConstraint(
            ["org_id", "user_id"],
            ["membership.org_id", "membership.user_id"],
            ondelete="CASCADE",
        ),
        Index("ix_desktop_pairing_expires_at", "expires_at"),
    )


class DesktopDevice(Base):
    """A linked computer. Acts as the user who paired it, inside one workspace, and can only call the
    /api/device routes. Only the SHA-256 of its bearer token is stored."""

    __tablename__ = "desktop_device"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    label: Mapped[str] = mapped_column(sa.Text)
    token_hash: Mapped[str] = mapped_column(sa.Text)
    client_version: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    last_seen_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_desktop_device_token_hash"),
        ForeignKeyConstraint(
            ["org_id", "user_id"],
            ["membership.org_id", "membership.user_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("length(trim(label)) BETWEEN 1 AND 60", name="label_length"),
        Index("ix_desktop_device_org_id_user_id", "org_id", "user_id"),
    )


# ---- Phase 21: the photographer portfolio -----------------------------------------------------------
class PortfolioOldSlug(Base):
    """22.7: an address a portfolio used to have. It sends visitors on to the current address and cannot
    be taken by another studio (the studio itself can take it back)."""

    __tablename__ = "portfolio_old_slug"
    slug: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("portfolio.org_id", ondelete="CASCADE"), index=True)
    retired_at: Mapped[datetime] = created()


class Portfolio(Base):
    """A studio's public portfolio. One row per workspace. The page lives at /p/<slug>. Like an
    invitation, the content goes draft -> publish: visitors read only `published`, and only while
    `live`. Photos are referenced by asset id (never copied) and are re-checked on every request, so a
    photo that is hidden, trashed or deleted drops off the page at once. `authorization_*` records what
    the publisher confirmed about the right to show the photos. `custom_domain` is only a record: nothing
    is served by host name."""

    __tablename__ = "portfolio"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    slug: Mapped[str] = mapped_column(sa.Text)
    draft: Mapped[dict | None] = mapped_column(JSONB)
    published: Mapped[dict | None] = mapped_column(JSONB)
    live: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    version: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    indexable: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    enquiry_enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    custom_domain: Mapped[str | None] = mapped_column(sa.Text)
    authorization_version: Mapped[str | None] = mapped_column(sa.Text)
    authorized_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    authorized_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    authorized_photo_count: Mapped[int | None] = mapped_column(sa.Integer)
    draft_updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    draft_updated_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("slug", name="uq_portfolio_slug"),
        UniqueConstraint("custom_domain", name="uq_portfolio_custom_domain"),
        CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$'", name="slug_format"),
        CheckConstraint("NOT live OR published IS NOT NULL", name="live_needs_published"),
        CheckConstraint(
            "custom_domain IS NULL OR custom_domain = lower(custom_domain)", name="domain_lower"
        ),
    )


# ---------------------------------------------------------------------------------------------
# Phase 22: subscription, billing and platform administration
# ---------------------------------------------------------------------------------------------
PLAN_KINDS = ("free", "paid", "custom", "legacy")
BILLING_CYCLES = ("monthly", "quarterly", "half_yearly", "annual")
SUBSCRIPTION_STATES = ("active", "past_due", "expired", "canceled")
INVOICE_SERIES = ("INV", "CN")  # tax invoice, credit note
INVOICE_KINDS = ("subscription", "event_pass", "addon", "manual", "credit_note")
INVOICE_STATES = ("open", "paid", "void")
OFFLINE_PAYMENT_CHANNELS = ("bank", "upi", "cash", "cheque", "card", "other")
PAYMENT_CHANNELS = ("gateway", *OFFLINE_PAYMENT_CHANNELS)
PASS_KINDS = ("single", "plus")
PAYMENT_EVENT_STATES = ("received", "applied", "ignored", "failed")
AUTOPAY_STATES = ("created", "active", "retrying", "halted", "cancel_pending", "cancelled", "completed")
REFUND_STATES = ("pending", "processed", "failed")
REFUND_SCOPES = ("platform", "studio")
STUDIO_ORDER_STATES = ("created", "paid", "failed")


class Plan(Base):
    """The plan catalogue. NULL limit = unlimited. Prices are whole paise before GST, per billing
    cycle, and are copied into an invoice when it is made (editing a price never changes an invoice).
    The seeded values are DRAFTS from the owner's market research (open decision D19)."""

    __tablename__ = "plan"
    key: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    name: Mapped[str] = mapped_column(sa.Text)
    kind: Mapped[str] = mapped_column(sa.Text)
    frame_limit: Mapped[int | None] = mapped_column(sa.Integer)
    live_event_limit: Mapped[int | None] = mapped_column(sa.Integer)
    seat_limit: Mapped[int | None] = mapped_column(sa.Integer)
    # 22.3: SMS + WhatsApp messages a workspace may send each month (NULL = no limit)
    message_allowance: Mapped[int | None] = mapped_column(sa.Integer)
    # 22.5: what the plan includes (NULL = everything), photos the desktop app may cull a month
    # (NULL = no limit) and how long a gallery made on this plan stays open (NULL = while it is paid)
    features: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    cull_allowance: Mapped[int | None] = mapped_column(sa.Integer)
    gallery_days: Mapped[int | None] = mapped_column(sa.Integer)
    prices: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    sort: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    active: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    updated_at: Mapped[datetime] = created()
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        CheckConstraint(_in("kind", PLAN_KINDS), name="kind_valid"),
        CheckConstraint(
            "(frame_limit IS NULL OR frame_limit >= 0) AND (live_event_limit IS NULL OR "
            "live_event_limit >= 0) AND (seat_limit IS NULL OR seat_limit >= 1)",
            name="limits_valid",
        ),
    )


class Subscription(Base):
    """One per workspace. A workspace WITHOUT a row is a founding workspace: no limits (the 'founders'
    plan). Billing never deletes or hides anything: an expired or suspended workspace can still view
    and download, it just cannot add."""

    __tablename__ = "subscription"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    plan_key: Mapped[str] = mapped_column(sa.ForeignKey("plan.key"))
    cycle: Mapped[str | None] = mapped_column(sa.Text)  # NULL on a free or complimentary plan
    state: Mapped[str] = mapped_column(sa.Text, server_default="active")
    period_start: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    grace_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    # admin-set limits that replace the plan's (keys: frames, events, seats, storage_bytes)
    overrides: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    extra_frames: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    extra_seats: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))
    complimentary: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    renewal_reminded_for: Mapped[date | None] = mapped_column(sa.Date)  # the period end already reminded about
    dunning_step: Mapped[int] = mapped_column(sa.Integer, server_default=text("0"))  # reminders sent while past due
    provider: Mapped[str | None] = mapped_column(sa.Text)
    provider_ref: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("state", SUBSCRIPTION_STATES), name="state_valid"),
        CheckConstraint(
            "cycle IS NULL OR " + _in("cycle", BILLING_CYCLES), name="cycle_valid"
        ),
        CheckConstraint("extra_frames >= 0 AND extra_seats >= 0", name="extras_non_negative"),
    )


class EventPass(Base):
    """A one-off pass for one event: its own Frame allowance and a live window, no subscription."""

    __tablename__ = "event_pass"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.Text)
    frames: Mapped[int] = mapped_column(sa.Integer)
    valid_days: Mapped[int] = mapped_column(sa.Integer)
    bought_at: Mapped[datetime] = created()
    activate_by: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("event.id", ondelete="SET NULL")
    )
    activated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        CheckConstraint(_in("kind", PASS_KINDS), name="kind_valid"),
        CheckConstraint("frames > 0 AND valid_days > 0", name="size_positive"),
        CheckConstraint(
            "event_id IS NULL OR activated_at IS NOT NULL",
            name="activation_consistent",
        ),
        Index("ix_event_pass_org_id", "org_id"),
        Index("ix_event_pass_event_id", "event_id"),
    )


class BillingProfile(Base):
    """What goes on a workspace's invoices. The GSTIN is a business identifier, never a person's."""

    __tablename__ = "billing_profile"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    legal_name: Mapped[str | None] = mapped_column(sa.Text)
    gstin: Mapped[str | None] = mapped_column(sa.Text)
    address: Mapped[str | None] = mapped_column(sa.Text)
    state_code: Mapped[str | None] = mapped_column(sa.Text)  # two digits, as in a GSTIN
    billing_email: Mapped[str | None] = mapped_column(sa.Text)
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(
            "gstin IS NULL OR gstin ~ '^[0-9]{2}[A-Z0-9]{10}[0-9]{1}[A-Z0-9]{1}[A-Z0-9]{1}$'",
            name="gstin_format",
        ),
        CheckConstraint("state_code IS NULL OR state_code ~ '^[0-9]{2}$'", name="state_code_format"),
    )


class PlatformSetting(Base):
    """The platform operator's own invoicing details and billing rules (a single row)."""

    __tablename__ = "platform_setting"
    id: Mapped[int] = mapped_column(sa.Integer, primary_key=True)
    supplier_name: Mapped[str | None] = mapped_column(sa.Text)
    supplier_gstin: Mapped[str | None] = mapped_column(sa.Text)
    supplier_address: Mapped[str | None] = mapped_column(sa.Text)
    supplier_state_code: Mapped[str | None] = mapped_column(sa.Text)
    sac_code: Mapped[str | None] = mapped_column(sa.Text)
    invoice_footer: Mapped[str | None] = mapped_column(sa.Text)
    grace_days: Mapped[int] = mapped_column(sa.Integer, server_default=text("7"))
    # 22.5: how many workspaces on the free plan one person may own
    free_workspace_limit: Mapped[int] = mapped_column(sa.Integer, server_default=text("2"))
    # 22.7: has the background worker been silent? ("ok" or "down"; one alert per outage)
    worker_alert_state: Mapped[str] = mapped_column(sa.Text, server_default=text("'ok'"))
    worker_alert_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    storage_caps: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    updated_at: Mapped[datetime] = created()
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("grace_days BETWEEN 0 AND 60", name="grace_days_range"),
    )


class BillingInvoice(Base):
    """A platform invoice (or credit note) to a workspace. While `open` it is only an order awaiting
    payment and has no number; the number is assigned when it is paid (so numbers have no gaps),
    after which the invoice is frozen: a mistake is fixed with a credit note, never an edit. Amounts
    are whole paise. NOT a certified tax invoice until the supplier details are set (D19)."""

    __tablename__ = "billing_invoice"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    series: Mapped[str] = mapped_column(sa.Text, server_default="INV")
    fy: Mapped[str | None] = mapped_column(sa.Text)  # "2026-27"
    seq: Mapped[int | None] = mapped_column(sa.Integer)
    number: Mapped[str | None] = mapped_column(sa.Text)
    kind: Mapped[str] = mapped_column(sa.Text)
    state: Mapped[str] = mapped_column(sa.Text, server_default="open")
    lines: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    subtotal_paise: Mapped[int] = mapped_column(sa.BigInteger)
    cgst_paise: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    sgst_paise: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    igst_paise: Mapped[int] = mapped_column(sa.BigInteger, server_default=text("0"))
    total_paise: Mapped[int] = mapped_column(sa.BigInteger)
    customer: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    supplier: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    credit_note_of: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("billing_invoice.id", ondelete="RESTRICT")
    )
    # what paying it does: {"type": "subscription", "plan": ..., "cycle": ...} or {"type": "pass", ...}
    purchase: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    provider: Mapped[str | None] = mapped_column(sa.Text)
    provider_order_ref: Mapped[str | None] = mapped_column(sa.Text)
    provider_payment_ref: Mapped[str | None] = mapped_column(sa.Text)
    paid_method: Mapped[str | None] = mapped_column(sa.Text)  # gateway | offline
    payment_channel: Mapped[str | None] = mapped_column(sa.Text)  # gateway | bank | upi | cash | cheque | card | other
    payment_details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    collected_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    paid_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    voided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(sa.Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("series", INVOICE_SERIES), name="series_valid"),
        CheckConstraint(_in("kind", INVOICE_KINDS), name="kind_valid"),
        CheckConstraint(_in("state", INVOICE_STATES), name="state_valid"),
        CheckConstraint(
            f"payment_channel IS NULL OR payment_channel IN ({', '.join(repr(c) for c in PAYMENT_CHANNELS)})",
            name="payment_channel_valid",
        ),
        CheckConstraint("subtotal_paise >= 0 AND total_paise >= 0", name="amounts_non_negative"),
        CheckConstraint(
            "total_paise = subtotal_paise + cgst_paise + sgst_paise + igst_paise",
            name="total_adds_up",
        ),
        CheckConstraint("(state = 'paid') = (number IS NOT NULL)", name="number_iff_paid"),
        UniqueConstraint("series", "fy", "seq", name="uq_billing_invoice_series_fy_seq"),
        UniqueConstraint("number", name="uq_billing_invoice_number"),
        Index("ix_billing_invoice_org_id_created_at", "org_id", "created_at"),
        Index("ix_billing_invoice_provider_order_ref", "provider", "provider_order_ref"),
        Index("ix_billing_invoice_state_created_at", "state", "created_at"),
        Index("ix_billing_invoice_payment_channel", "payment_channel"),
    )


class GatewaySubscription(Base):
    """Automatic payment for a workspace's plan: the mandate held by the payment gateway. The amounts
    are fixed when it is set up, so every charge gets an invoice for exactly what was agreed."""

    __tablename__ = "gateway_subscription"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(sa.Text)
    ref: Mapped[str] = mapped_column(sa.Text)  # the gateway's subscription id
    purchase: Mapped[dict] = mapped_column(JSONB)  # plan, cycle, extras
    lines: Mapped[list] = mapped_column(JSONB)
    amounts: Mapped[dict] = mapped_column(JSONB)  # subtotal, cgst, sgst, igst, total (paise)
    state: Mapped[str] = mapped_column(sa.Text, server_default="created")
    created_by: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("state", AUTOPAY_STATES), name="state_valid"),
        UniqueConstraint("provider", "ref", name="uq_gateway_subscription_provider_ref"),
        Index("ix_gateway_subscription_org_id", "org_id"),
    )


class GatewayPlan(Base):
    """A price the gateway was told about, so it is created there only once. No personal data."""

    __tablename__ = "gateway_plan"
    id: Mapped[uuid.UUID] = pk()
    provider: Mapped[str] = mapped_column(sa.Text)
    period: Mapped[str] = mapped_column(sa.Text)
    every: Mapped[int] = mapped_column(sa.Integer)
    amount_paise: Mapped[int] = mapped_column(sa.BigInteger)
    ref: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("provider", "period", "every", "amount_paise", name="uq_gateway_plan_price"),
    )


class GatewayRefund(Base):
    """Money returned through a gateway: of a platform invoice, or of a studio client's payment."""

    __tablename__ = "gateway_refund"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(sa.Text)
    provider: Mapped[str] = mapped_column(sa.Text)
    payment_ref: Mapped[str] = mapped_column(sa.Text)
    ref: Mapped[str | None] = mapped_column(sa.Text)  # the gateway's refund id, once known
    amount_paise: Mapped[int] = mapped_column(sa.BigInteger)
    state: Mapped[str] = mapped_column(sa.Text, server_default="pending")
    reason: Mapped[str | None] = mapped_column(sa.Text)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)  # billing_invoice or crm_doc, by scope
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    created_by: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("state", REFUND_STATES), name="state_valid"),
        CheckConstraint(_in("scope", REFUND_SCOPES), name="scope_valid"),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        UniqueConstraint("org_id", "ref", name="uq_gateway_refund_org_id_ref"),
        Index("ix_gateway_refund_payment_ref", "payment_ref"),
    )


class StudioGateway(Base):
    """A studio's OWN payment account, for its clients' invoices. Secrets are stored encrypted
    (AFM_ENCRYPTION_KEY) and never sent back to any browser."""

    __tablename__ = "studio_gateway"
    org_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(sa.Text)
    key_id: Mapped[str] = mapped_column(sa.Text)
    key_secret_enc: Mapped[str] = mapped_column(sa.Text)
    webhook_secret_enc: Mapped[str] = mapped_column(sa.Text)
    hook_id: Mapped[str] = mapped_column(sa.Text)  # the random part of this studio's webhook address
    enabled: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("true"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("hook_id", name="uq_studio_gateway_hook_id"),)


class StudioOrder(Base):
    """A client's online payment attempt for a studio invoice."""

    __tablename__ = "studio_order"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    invoice_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    provider: Mapped[str] = mapped_column(sa.Text)
    order_ref: Mapped[str] = mapped_column(sa.Text)
    amount_minor: Mapped[int] = mapped_column(sa.BigInteger)
    state: Mapped[str] = mapped_column(sa.Text, server_default="created")
    payment_ref: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("state", STUDIO_ORDER_STATES), name="state_valid"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        UniqueConstraint("org_id", "order_ref", name="uq_studio_order_org_id_order_ref"),
        Index("ix_studio_order_invoice_id", "invoice_id"),
    )


class PaymentEvent(Base):
    """A payment-gateway webhook, kept by id only (no card data, no personal data). (provider,
    event_id) is unique, so a replayed webhook is recognised and changes nothing."""

    __tablename__ = "payment_event"
    id: Mapped[uuid.UUID] = pk()
    provider: Mapped[str] = mapped_column(sa.Text)
    event_id: Mapped[str] = mapped_column(sa.Text)
    kind: Mapped[str] = mapped_column(sa.Text)
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("organization.id", ondelete="SET NULL")
    )
    ref: Mapped[str | None] = mapped_column(sa.Text)
    amount_paise: Mapped[int | None] = mapped_column(sa.BigInteger)
    state: Mapped[str] = mapped_column(sa.Text, server_default="received")
    note: Mapped[str | None] = mapped_column(sa.Text)
    received_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint(_in("state", PAYMENT_EVENT_STATES), name="state_valid"),
        UniqueConstraint("provider", "event_id", name="uq_payment_event_provider_event"),
    )


class DarkroomRequest(Base):
    """22.5: a studio asking about the custom (Darkroom) plan."""

    __tablename__ = "darkroom_request"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("app_user.id", ondelete="SET NULL"))
    contact_name: Mapped[str] = mapped_column(sa.Text)
    email: Mapped[str] = mapped_column(sa.Text)
    phone: Mapped[str | None] = mapped_column(sa.Text)
    message: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = created()
    handled_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (Index("ix_darkroom_request_org_id", "org_id"),)


# ---- Phase 26: reusable design templates and watermark presets --------------------------------------
MAX_DESIGN_TEMPLATES = 30
MAX_WATERMARK_PRESETS = 30
MAX_TEMPLATE_NAME = 60


class DesignTemplate(Base):
    """A named gallery look a workspace can apply to any of its events. It stores only the choices that
    are not about one event's own photos (no cover photo, headline, description or featured sets), as
    JSON validated by `app.gallery_design.TemplateConfig`. Applying COPIES it into an event's draft."""

    __tablename__ = "design_template"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(sa.Text)
    config: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        Index("ix_design_template_org_id", "org_id"),
        Index("uq_design_template_org_name", "org_id", text("lower(name)"), unique=True),
    )


class WatermarkPreset(Base):
    """A named watermark setup a workspace can apply to any of its events (text position, strength,
    padding, the workspace logo or none, an optional text). Applying COPIES it into the event's overlay,
    so editing or deleting a preset never changes a gallery that already used it. At most one preset is
    the workspace default; it is applied to every NEW event."""

    __tablename__ = "watermark_preset"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(sa.Text)
    config: Mapped[dict] = mapped_column(JSONB)
    is_default: Mapped[bool] = mapped_column(sa.Boolean, server_default=text("false"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()
    __table_args__ = (
        Index("ix_watermark_preset_org_id", "org_id"),
        Index("uq_watermark_preset_org_name", "org_id", text("lower(name)"), unique=True),
        Index(
            "uq_watermark_preset_one_default",
            "org_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )
