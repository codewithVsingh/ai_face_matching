"""phase 18: analytics and corporate solutions

Additive only: six new tables and two nullable columns, nothing existing changes.
* event_metric_day: durable daily counters (today: e-mail delivery outcomes, back-filled from the outbox rows that still exist)
* event_sponsor, event_overlay: sponsor branding and the look of the photo overlay
* event_report_link: the read-only report link (the link itself is derived)
* lead_capture, lead: the consent-based "stay in touch" card and what guests ticked
* event.guest_paused_at / guest_pause_note: the "pause guest access" switch

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0014'
down_revision: str | Sequence[str] | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('event_metric_day',
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('metric', sa.Text(), nullable=False),
    sa.Column('value', sa.BigInteger(), server_default=sa.text('0'), nullable=False),
    sa.CheckConstraint('value >= 0', name=op.f('ck_event_metric_day_value_non_negative')),
    sa.ForeignKeyConstraint(['event_id'], ['event.id'], name=op.f('fk_event_metric_day_event_id_event'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('event_id', 'day', 'metric', name=op.f('pk_event_metric_day'))
    )
    op.create_table('event_report_link',
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('link_version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('link_version >= 1', name=op.f('ck_event_report_link_link_version_positive')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_event_report_link_event_id_event'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_event_report_link'))
    )
    op.create_table('event_sponsor',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('url', sa.Text(), nullable=True),
    sa.Column('logo_data', sa.LargeBinary(), nullable=True),
    sa.Column('logo_content_type', sa.Text(), nullable=True),
    sa.Column('logo_sha256', sa.Text(), nullable=True),
    sa.Column('sort_order', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('show_in_gallery', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('use_in_overlay', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("url IS NULL OR url LIKE 'https://%%'", name=op.f('ck_event_sponsor_url_https')),
    sa.CheckConstraint('length(trim(name)) BETWEEN 1 AND 80', name=op.f('ck_event_sponsor_name_length')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_event_sponsor_event_id_event'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_event_sponsor')),
    sa.UniqueConstraint('id', 'event_id', name='uq_event_sponsor_id_event_id')
    )
    op.create_index('ix_event_sponsor_event_id_sort_order', 'event_sponsor', ['event_id', 'sort_order'], unique=False)
    op.create_table('lead',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=True),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('company', sa.Text(), nullable=True),
    sa.Column('state', sa.Text(), server_default='pending', nullable=False),
    sa.Column('notice_version', sa.Integer(), nullable=False),
    sa.Column('notice_text', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("state IN ('pending', 'confirmed', 'unverified')", name=op.f('ck_lead_state_valid')),
    sa.CheckConstraint('company IS NULL OR length(trim(company)) BETWEEN 1 AND 100', name=op.f('ck_lead_company_length')),
    sa.CheckConstraint('name IS NULL OR length(trim(name)) BETWEEN 1 AND 100', name=op.f('ck_lead_name_length')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_lead_event_id_event'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_lead'))
    )
    op.create_index('ix_lead_event_id_created_at', 'lead', ['event_id', 'created_at'], unique=False)
    op.create_index('ix_lead_state_created_at', 'lead', ['state', 'created_at'], unique=False)
    op.create_index('uq_lead_event_id_email', 'lead', ['event_id', sa.literal_column('lower(email)')], unique=True)
    op.create_table('event_overlay',
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('text_position', sa.Text(), server_default='tiled', nullable=False),
    sa.Column('text_opacity', sa.Integer(), server_default=sa.text('59'), nullable=False),
    sa.Column('logo_source', sa.Text(), server_default='none', nullable=False),
    sa.Column('sponsor_id', sa.Uuid(), nullable=True),
    sa.Column('logo_position', sa.Text(), server_default='bottom_right', nullable=False),
    sa.Column('logo_opacity', sa.Integer(), server_default=sa.text('85'), nullable=False),
    sa.Column('logo_scale', sa.Integer(), server_default=sa.text('18'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("logo_position IN ('top_left', 'top_center', 'top_right', 'middle_left', 'center', 'middle_right', 'bottom_left', 'bottom_center', 'bottom_right')", name=op.f('ck_event_overlay_logo_position_valid')),
    sa.CheckConstraint("logo_source IN ('none', 'workspace', 'sponsor')", name=op.f('ck_event_overlay_logo_source_valid')),
    sa.CheckConstraint("text_position IN ('tiled', 'center', 'top_left', 'top_right', 'bottom_left', 'bottom_right')", name=op.f('ck_event_overlay_text_position_valid')),
    sa.CheckConstraint('logo_opacity BETWEEN 10 AND 100', name=op.f('ck_event_overlay_logo_opacity_range')),
    sa.CheckConstraint('logo_scale BETWEEN 8 AND 40', name=op.f('ck_event_overlay_logo_scale_range')),
    sa.CheckConstraint('text_opacity BETWEEN 10 AND 100', name=op.f('ck_event_overlay_text_opacity_range')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_event_overlay_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sponsor_id', 'event_id'], ['event_sponsor.id', 'event_sponsor.event_id'], name=op.f('fk_event_overlay_sponsor_id_event_sponsor'), ondelete='SET NULL (sponsor_id)'),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_event_overlay'))
    )
    op.create_table('lead_capture',
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('headline', sa.Text(), server_default='Stay in touch', nullable=False),
    sa.Column('purpose', sa.Text(), server_default='', nullable=False),
    sa.Column('recipient_label', sa.Text(), server_default='', nullable=False),
    sa.Column('share_with_sponsor_id', sa.Uuid(), nullable=True),
    sa.Column('ask_name', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('ask_company', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('notice_version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_by', sa.Uuid(), nullable=True),
    sa.CheckConstraint('length(headline) BETWEEN 1 AND 80', name=op.f('ck_lead_capture_headline_length')),
    sa.CheckConstraint('length(purpose) <= 200', name=op.f('ck_lead_capture_purpose_length')),
    sa.CheckConstraint('length(recipient_label) <= 80', name=op.f('ck_lead_capture_recipient_length')),
    sa.CheckConstraint('notice_version >= 1', name=op.f('ck_lead_capture_notice_version_positive')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_lead_capture_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['share_with_sponsor_id', 'event_id'], ['event_sponsor.id', 'event_sponsor.event_id'], name=op.f('fk_lead_capture_share_with_sponsor_id_event_sponsor'), ondelete='SET NULL (share_with_sponsor_id)'),
    sa.ForeignKeyConstraint(['updated_by'], ['app_user.id'], name=op.f('fk_lead_capture_updated_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_lead_capture'))
    )
    op.add_column('event', sa.Column('guest_paused_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('event', sa.Column('guest_pause_note', sa.Text(), nullable=True))
    op.create_check_constraint(op.f('ck_event_pause_note_length'), 'event', 'guest_pause_note IS NULL OR length(guest_pause_note) <= 200')
    # e-mail delivery outcomes already finished are counted once here; from now on the outbox adds
    # to these rows as it finishes a message, so deleting old outbox rows never loses the numbers
    op.execute("""
        INSERT INTO event_metric_day (event_id, day, metric, value)
        SELECT event_id,
               (finished_at AT TIME ZONE 'UTC')::date,
               'mail.' || CASE WHEN state = 'sent' THEN 'sent'
                               WHEN failure_code = 'expired' THEN 'expired'
                               ELSE 'failed' END
                       || '.' || split_part(kind, '.', 1),
               count(*)
        FROM outbound_message
        WHERE event_id IS NOT NULL AND finished_at IS NOT NULL AND state IN ('sent', 'failed')
        GROUP BY 1, 2, 3
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_event_pause_note_length'), 'event', type_='check')
    op.drop_column('event', 'guest_pause_note')
    op.drop_column('event', 'guest_paused_at')
    op.drop_table('lead_capture')
    op.drop_table('event_overlay')
    op.drop_index('uq_lead_event_id_email', table_name='lead')
    op.drop_index('ix_lead_state_created_at', table_name='lead')
    op.drop_index('ix_lead_event_id_created_at', table_name='lead')
    op.drop_table('lead')
    op.drop_index('ix_event_sponsor_event_id_sort_order', table_name='event_sponsor')
    op.drop_table('event_sponsor')
    op.drop_table('event_report_link')
    op.drop_table('event_metric_day')
