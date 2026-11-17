"""Durable scoped escrow settlement polling; no financial authority."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = 'c03g20261117g'
down_revision = 'c03f20261117f'
branch_labels = depends_on = None


def upgrade():
    op.create_table('payluk_settlement_polls',
        sa.Column('attempt_id', pg.UUID(as_uuid=True), sa.ForeignKey('payluk_order_bindings.attempt_id', ondelete='RESTRICT'), primary_key=True),
        sa.Column('credential_scope', sa.String(64), nullable=False), sa.Column('context_digest', sa.String(64), nullable=False),
        sa.Column('state', sa.String(16), nullable=False), sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_at', sa.DateTime(timezone=True), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('claim_id', pg.UUID(as_uuid=True)), sa.Column('lease_until', sa.DateTime(timezone=True)),
        sa.Column('event_id', pg.UUID(as_uuid=True), sa.ForeignKey('outbox_events.id', ondelete='RESTRICT')),
        sa.Column('reason', sa.String(40)), sa.Column('encrypted_record', sa.Text()), sa.Column('record_digest', sa.String(64)),
        sa.Column('observed_at', sa.DateTime(timezone=True)),
        sa.CheckConstraint("state IN ('ready','reading','review') AND attempts>=0", name='ck_payluk_settlement_poll_state'))
    op.create_index('ix_payluk_settlement_poll_due', 'payluk_settlement_polls', ['state', 'next_at'])


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_settlement_polls)
        THEN RAISE EXCEPTION 'Settlement polling evidence must be retained'; END IF; END $$;""")
    op.drop_table('payluk_settlement_polls')
