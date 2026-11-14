"""Retained staging application decisions and transactional outbox reference."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = 'c02j20261114e'
down_revision = 'c02i20261114d'
branch_labels = depends_on = None


def upgrade():
    op.create_table('payluk_capture_applications',
        sa.Column('attempt_id', pg.UUID(as_uuid=True), sa.ForeignKey('payluk_capture_checkpoints.attempt_id', ondelete='RESTRICT'), primary_key=True),
        sa.Column('generation', pg.UUID(as_uuid=True), nullable=False),
        sa.Column('evidence_digest', sa.String(64), nullable=False),
        sa.Column('credential_scope', sa.String(64), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('reason', sa.String(40)),
        sa.Column('event_id', pg.UUID(as_uuid=True), sa.ForeignKey('outbox_events.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("state IN ('queued','applied','recovery','review')", name='ck_payluk_application_state'))


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_capture_applications) THEN
        RAISE EXCEPTION 'Payluk application decisions must be retained';
      END IF;
    END $$;""")
    op.drop_table('payluk_capture_applications')
