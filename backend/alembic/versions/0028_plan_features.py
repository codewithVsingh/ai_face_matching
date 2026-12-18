"""plan features and add-ons (22.5)

Additive only. Seeded plans get their features; a plan the administrator added keeps everything
(NULL), and no existing event gets a keepsake window.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-18

"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)
_LENS = ["logo", "desktop"]
_PRIME = [*_LENS, "watermark", "no_badge", "proofing"]
_ZOOM = [*_PRIME, "invitations", "analytics_basic"]
_WIDE = [*_ZOOM, "crm", "analytics_full"]
# key: (features, culled photos a month, gallery days)
_PLANS = {
    "pinhole": ([], 0, 60),
    "lens": (_LENS, 1000, None),
    "prime": (_PRIME, 5000, None),
    "zoom": (_ZOOM, None, None),
    "wide": (_WIDE, None, None),
    "panorama": ([*_WIDE, "own_domain"], None, None),
}


def upgrade() -> None:
    op.add_column("plan", sa.Column("features", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("plan", sa.Column("cull_allowance", sa.Integer(), nullable=True))
    op.add_column("plan", sa.Column("gallery_days", sa.Integer(), nullable=True))
    for key, (features, cull, days) in _PLANS.items():
        op.execute(
            sa.text(
                "UPDATE plan SET features = CAST(:f AS jsonb), cull_allowance = :c, gallery_days = :d "
                "WHERE key = :k"
            ).bindparams(f=json.dumps(features), c=cull, d=days, k=key)
        )
    for name in ("keepsake_from", "keepsake_extended_until", "keepsake_warned_at"):
        op.add_column("event", sa.Column(name, _TS, nullable=True))
    op.add_column("event", sa.Column("sponsor_strip", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column(
        "platform_setting",
        sa.Column("free_workspace_limit", sa.Integer(), server_default=sa.text("2"), nullable=False),
    )
    op.create_table(
        "darkroom_request",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("contact_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("handled_at", _TS, nullable=True),
        sa.ForeignKeyConstraint(["org_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_darkroom_request_org_id", "darkroom_request", ["org_id"])


def downgrade() -> None:
    op.drop_table("darkroom_request")
    op.drop_column("platform_setting", "free_workspace_limit")
    for name in ("sponsor_strip", "keepsake_warned_at", "keepsake_extended_until", "keepsake_from"):
        op.drop_column("event", name)
    for name in ("gallery_days", "cull_allowance", "features"):
        op.drop_column("plan", name)
