"""Phase 27: per-photo hearts and downloads (anonymous tallies), the optional registration gate

Additive only:
* `asset_tally`: one row per photo with how many guests hearted it and downloaded it. Counts only: no
  guest, session, e-mail or time of day is stored, so a tally cannot be joined to a person.
* `lead_capture.gate`: the studio may ask for name and e-mail before the gallery opens (default off).
* `lead.source` / `lead.marketing_ok`: where a row came from, and whether the guest also agreed to be
  contacted (rows that already exist were given on the "stay in touch" card, so they are `card` / true).
* `guest_session.lead_gate_passed_at`: the visit that gave its details (no link to the lead row).

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "asset_tally",
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("hearts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("downloads", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id", "event_id"],
            ["media_asset.id", "media_asset.event_id"],
            name=op.f("fk_asset_tally_asset_id_media_asset"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("asset_id", name=op.f("pk_asset_tally")),
        sa.CheckConstraint("hearts >= 0 AND downloads >= 0", name=op.f("ck_asset_tally_non_negative")),
    )
    op.create_index("ix_asset_tally_event_hearts", "asset_tally", ["event_id", sa.text("hearts DESC")])
    op.create_index("ix_asset_tally_event_downloads", "asset_tally", ["event_id", sa.text("downloads DESC")])
    op.add_column("lead_capture", sa.Column("gate", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("lead", sa.Column("source", sa.Text(), server_default="card", nullable=False))
    op.add_column("lead", sa.Column("marketing_ok", sa.Boolean(), server_default=sa.text("true"), nullable=False))
    op.create_check_constraint(op.f("ck_lead_source_valid"), "lead", "source IN ('card', 'gate')")
    op.add_column("guest_session", sa.Column("lead_gate_passed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("guest_session", "lead_gate_passed_at")
    op.drop_constraint(op.f("ck_lead_source_valid"), "lead", type_="check")
    op.drop_column("lead", "marketing_ok")
    op.drop_column("lead", "source")
    op.drop_column("lead_capture", "gate")
    op.drop_index("ix_asset_tally_event_downloads", table_name="asset_tally")
    op.drop_index("ix_asset_tally_event_hearts", table_name="asset_tally")
    op.drop_table("asset_tally")
