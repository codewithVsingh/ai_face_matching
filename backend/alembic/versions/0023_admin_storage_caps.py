"""admin storage caps: add platform_setting.storage_caps

Additive: per-provider advisory storage cap map (`{"b2": bytes, ...}`).

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0023"
down_revision: str | Sequence[str] | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_setting",
        sa.Column(
            "storage_caps",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("platform_setting", "storage_caps")
