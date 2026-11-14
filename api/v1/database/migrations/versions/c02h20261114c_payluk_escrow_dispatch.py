"""One committed escrow-create claim per staging payment attempt."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision='c02h20261114c'
down_revision='c02g20261114b'
branch_labels=depends_on=None


def upgrade():
    op.create_table('payluk_escrow_dispatches',
        sa.Column('attempt_id',pg.UUID(as_uuid=True),sa.ForeignKey('commerce_payment_attempts.id',ondelete='RESTRICT'),primary_key=True),
        sa.Column('merchant_id',sa.BigInteger(),nullable=False),sa.Column('environment',sa.String(8),nullable=False),
        sa.Column('credential_scope',sa.String(64),nullable=False),sa.Column('command_digest',sa.String(64),nullable=False),
        sa.Column('claim_id',pg.UUID(as_uuid=True),nullable=False),sa.Column('state',sa.String(16),nullable=False),
        sa.Column('max_delivery_days',sa.Integer(),nullable=False),sa.Column('encrypted_response',sa.Text()),
        sa.Column('read_claim',pg.UUID(as_uuid=True)),sa.Column('read_until',sa.DateTime(timezone=True)),
        sa.Column('read_attempts',sa.Integer(),nullable=False),sa.Column('submitted_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint("environment='test' AND merchant_id>0",name='ck_payluk_escrow_scope'),
        sa.CheckConstraint("state IN ('submitting','received','verifying','bound','unknown','review')",name='ck_payluk_escrow_dispatch_state'),
        sa.CheckConstraint('max_delivery_days>=1 AND max_delivery_days<=365 AND read_attempts>=0',name='ck_payluk_escrow_dispatch_limits'),
        sa.CheckConstraint("state NOT IN ('received','verifying','bound') OR encrypted_response IS NOT NULL",name='ck_payluk_escrow_response'))
    op.create_index('ix_payluk_escrow_recovery','payluk_escrow_dispatches',['merchant_id','state','updated_at'])


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_escrow_dispatches) THEN
        RAISE EXCEPTION 'Payluk escrow submission provenance must be retained';
      END IF;
    END $$;""")
    op.drop_table('payluk_escrow_dispatches')
