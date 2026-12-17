"""phase 21: photographer portfolio

Additive:
* portfolio: one public portfolio per workspace (draft -> publish, slug, indexing choice, domain record)
* crm_lead.source accepts the new value 'portfolio' (the check constraint is widened; no data changes)

Downgrade rewrites any lead that came from a portfolio to 'other' before narrowing the check again.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0021'
down_revision: str | Sequence[str] | None = '0020'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = "source IN ('enquiry_form', 'manual', 'event_guest', 'referral', 'other')"
_NEW = "source IN ('enquiry_form', 'manual', 'event_guest', 'referral', 'other', 'portfolio')"


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('portfolio',
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('slug', sa.Text(), nullable=False),
    sa.Column('draft', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('published', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('live', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('version', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('indexable', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('enquiry_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('custom_domain', sa.Text(), nullable=True),
    sa.Column('authorization_version', sa.Text(), nullable=True),
    sa.Column('authorized_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('authorized_by', sa.Uuid(), nullable=True),
    sa.Column('authorized_photo_count', sa.Integer(), nullable=True),
    sa.Column('draft_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('draft_updated_by', sa.Uuid(), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("custom_domain IS NULL OR custom_domain = lower(custom_domain)", name=op.f('ck_portfolio_domain_lower')),
    sa.CheckConstraint("NOT live OR published IS NOT NULL", name=op.f('ck_portfolio_live_needs_published')),
    sa.CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$'", name=op.f('ck_portfolio_slug_format')),
    sa.ForeignKeyConstraint(['authorized_by'], ['app_user.id'], name=op.f('fk_portfolio_authorized_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['draft_updated_by'], ['app_user.id'], name=op.f('fk_portfolio_draft_updated_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['org_id'], ['organization.id'], name=op.f('fk_portfolio_org_id_organization'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['published_by'], ['app_user.id'], name=op.f('fk_portfolio_published_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('org_id', name=op.f('pk_portfolio')),
    sa.UniqueConstraint('custom_domain', name='uq_portfolio_custom_domain'),
    sa.UniqueConstraint('slug', name='uq_portfolio_slug')
    )
    op.drop_constraint(op.f('ck_crm_lead_source_valid'), 'crm_lead', type_='check')
    op.create_check_constraint(op.f('ck_crm_lead_source_valid'), 'crm_lead', _NEW)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE crm_lead SET source = 'other', source_detail = coalesce(source_detail, 'portfolio') WHERE source = 'portfolio'")
    op.drop_constraint(op.f('ck_crm_lead_source_valid'), 'crm_lead', type_='check')
    op.create_check_constraint(op.f('ck_crm_lead_source_valid'), 'crm_lead', _OLD)
    op.drop_table('portfolio')
