"""Durable budgeted capture checkpoints and encrypted canonical-read history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision='c02i20261114d'
down_revision='c02h20261114c'
branch_labels=depends_on=None


def upgrade():
    op.create_table('payluk_capture_checkpoints',
        sa.Column('attempt_id',pg.UUID(as_uuid=True),sa.ForeignKey('payluk_order_bindings.attempt_id',ondelete='RESTRICT'),primary_key=True),
        sa.Column('context_digest',sa.String(64),nullable=False),sa.Column('credential_scope',sa.String(64),nullable=False),
        sa.Column('generation',pg.UUID(as_uuid=True),nullable=False),sa.Column('state',sa.String(16),nullable=False),
        sa.Column('phase',sa.String(16),nullable=False),sa.Column('attempts',sa.Integer(),nullable=False),
        sa.Column('claim_id',pg.UUID(as_uuid=True)),sa.Column('lease_until',sa.DateTime(timezone=True)),
        sa.Column('next_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('recovery_id',pg.UUID(as_uuid=True),sa.ForeignKey('persisted_deadlines.id',ondelete='RESTRICT')),
        sa.Column('delivery_event_id',pg.UUID(as_uuid=True),sa.ForeignKey('outbox_events.id',ondelete='RESTRICT')),
        sa.Column('source_charge_id',sa.String(24)),sa.Column('verified_at',sa.DateTime(timezone=True)),sa.Column('encrypted_evidence',sa.Text()),sa.Column('evidence_digest',sa.String(64)),
        sa.Column('reason',sa.String(40)),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint("state IN ('pending','reading','verified','review') AND phase IN ('escrow','payment') AND attempts>=0",name='ck_payluk_capture_state'),
        sa.CheckConstraint("state!='reading' OR (claim_id IS NOT NULL AND lease_until IS NOT NULL)",name='ck_payluk_capture_lease'),
        sa.CheckConstraint("state!='verified' OR (encrypted_evidence IS NOT NULL AND evidence_digest IS NOT NULL AND verified_at IS NOT NULL)",name='ck_payluk_capture_evidence'))
    op.create_index('ix_payluk_capture_due','payluk_capture_checkpoints',['state','next_at'])
    op.create_table('payluk_capture_reads',
        sa.Column('id',pg.UUID(as_uuid=True),primary_key=True),
        sa.Column('attempt_id',pg.UUID(as_uuid=True),sa.ForeignKey('payluk_capture_checkpoints.attempt_id',ondelete='RESTRICT'),nullable=False),
        sa.Column('generation',pg.UUID(as_uuid=True),nullable=False),sa.Column('phase',sa.String(16),nullable=False),
        sa.Column('encrypted_record',sa.Text(),nullable=False),sa.Column('record_digest',sa.String(64),nullable=False),sa.Column('fetched_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('attempt_id','generation','phase',name='uq_payluk_capture_read'),sa.CheckConstraint("phase IN ('escrow','payment')",name='ck_payluk_capture_read_phase'))
    op.create_index('ix_payluk_capture_reads_attempt_id','payluk_capture_reads',['attempt_id'])


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_capture_checkpoints) OR EXISTS(SELECT 1 FROM payluk_capture_reads) THEN
        RAISE EXCEPTION 'Payluk capture evidence must be retained';
      END IF;
    END $$;""")
    op.drop_table('payluk_capture_reads');op.drop_table('payluk_capture_checkpoints')
