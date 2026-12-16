"""phase 17: digital invitations and RSVP

Additive only: two new tables, nothing existing changes.
* invitation: one per event; draft / published content, live RSVP rules, link version (the link itself is derived)
* rsvp_response: one guest's reply (answer, number of guests, optional note and optional e-mail for a reminder)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0013'
down_revision: str | Sequence[str] | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('invitation',
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('draft', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('published', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('live', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('version', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('link_version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=True),
    sa.Column('rsvp_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('rsvp_deadline_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('max_guests_per_reply', sa.Integer(), server_default=sa.text('4'), nullable=False),
    sa.Column('capacity_total', sa.Integer(), nullable=True),
    sa.Column('remind_days_before', sa.Integer(), server_default=sa.text('2'), nullable=True),
    sa.Column('last_manual_reminder_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('draft_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('draft_updated_by', sa.Uuid(), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('NOT live OR published IS NOT NULL', name=op.f('ck_invitation_live_needs_published')),
    sa.CheckConstraint('capacity_total IS NULL OR capacity_total BETWEEN 1 AND 5000', name=op.f('ck_invitation_capacity_range')),
    sa.CheckConstraint('link_version >= 1', name=op.f('ck_invitation_link_version_positive')),
    sa.CheckConstraint('max_guests_per_reply BETWEEN 1 AND 10', name=op.f('ck_invitation_max_guests_range')),
    sa.CheckConstraint('remind_days_before IS NULL OR remind_days_before BETWEEN 0 AND 14', name=op.f('ck_invitation_remind_days_range')),
    sa.ForeignKeyConstraint(['draft_updated_by'], ['app_user.id'], name=op.f('fk_invitation_draft_updated_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_invitation_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['published_by'], ['app_user.id'], name=op.f('fk_invitation_published_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_invitation'))
    )
    op.create_table('rsvp_response',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('attending', sa.Text(), nullable=False),
    sa.Column('guests', sa.Integer(), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('email', sa.Text(), nullable=True),
    sa.Column('email_state', sa.Text(), server_default='none', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('email_requested_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reminded_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(attending = 'no' AND guests = 0) OR (attending <> 'no' AND guests BETWEEN 1 AND 10)", name=op.f('ck_rsvp_response_guests_match_answer')),
    sa.CheckConstraint("(email IS NULL) = (email_state = 'none')", name=op.f('ck_rsvp_response_email_matches_state')),
    sa.CheckConstraint("attending IN ('yes', 'maybe', 'no')", name=op.f('ck_rsvp_response_attending_valid')),
    sa.CheckConstraint("email_state IN ('none', 'pending', 'active')", name=op.f('ck_rsvp_response_email_state_valid')),
    sa.CheckConstraint('length(trim(name)) BETWEEN 1 AND 100', name=op.f('ck_rsvp_response_name_length')),
    sa.CheckConstraint('note IS NULL OR length(note) BETWEEN 1 AND 300', name=op.f('ck_rsvp_response_note_length')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_rsvp_response_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['event_id'], ['invitation.event_id'], name=op.f('fk_rsvp_response_event_id_invitation'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rsvp_response'))
    )
    op.create_index('ix_rsvp_response_email_state', 'rsvp_response', ['email_state'], unique=False, postgresql_where=sa.text("email_state <> 'none'"))
    op.create_index('ix_rsvp_response_event_id_created_at', 'rsvp_response', ['event_id', 'created_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_rsvp_response_event_id_created_at', table_name='rsvp_response')
    op.drop_index('ix_rsvp_response_email_state', table_name='rsvp_response', postgresql_where=sa.text("email_state <> 'none'"))
    op.drop_table('rsvp_response')
    op.drop_table('invitation')
