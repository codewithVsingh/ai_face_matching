"""Phase 26: design templates, watermark presets and a finer watermark placement

Additive. Two new tables (a workspace's named gallery looks and named watermark setups), one nullable
column on `event_overlay` (padding; NULL = the automatic margin every overlay had so far) and a wider
list of allowed text positions. Nothing existing changes: no template, no preset and no padding is
exactly what every event had before.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_POSITIONS = ("tiled", "center", "top_left", "top_right", "bottom_left", "bottom_right")
NEW_POSITIONS = (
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


def _in(values: tuple[str, ...]) -> str:
    return "text_position IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column("event_overlay", sa.Column("padding", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_event_overlay_padding_range"),
        "event_overlay", "padding IS NULL OR padding BETWEEN 0 AND 15"
    )
    op.drop_constraint(op.f("ck_event_overlay_text_position_valid"), "event_overlay", type_="check")
    op.create_check_constraint(
        op.f("ck_event_overlay_text_position_valid"), "event_overlay", _in(NEW_POSITIONS)
    )

    op.create_table(
        "design_template",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_design_template_org_id", "design_template", ["org_id"])
    op.create_index(
        "uq_design_template_org_name", "design_template", ["org_id", sa.text("lower(name)")], unique=True
    )

    op.create_table(
        "watermark_preset",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_watermark_preset_org_id", "watermark_preset", ["org_id"])
    op.create_index(
        "uq_watermark_preset_org_name", "watermark_preset", ["org_id", sa.text("lower(name)")], unique=True
    )
    op.create_index(
        "uq_watermark_preset_one_default",
        "watermark_preset",
        ["org_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )


def downgrade() -> None:
    op.drop_table("watermark_preset")
    op.drop_table("design_template")
    # rows that use a new position go back to the default tiled stamp before the old rule returns
    op.execute(
        "UPDATE event_overlay SET text_position = 'tiled' WHERE text_position NOT IN ("
        + ", ".join(f"'{v}'" for v in OLD_POSITIONS)
        + ")"
    )
    op.drop_constraint(op.f("ck_event_overlay_text_position_valid"), "event_overlay", type_="check")
    op.create_check_constraint(
        op.f("ck_event_overlay_text_position_valid"), "event_overlay", _in(OLD_POSITIONS)
    )
    op.drop_constraint(op.f("ck_event_overlay_padding_range"), "event_overlay", type_="check")
    op.drop_column("event_overlay", "padding")
