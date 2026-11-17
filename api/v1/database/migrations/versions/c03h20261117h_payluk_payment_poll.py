"""Complete settlement monitoring with buyer payment reads and original-charge checks."""
from alembic import op
import sqlalchemy as sa
revision = 'c03h20261117h'
down_revision = 'c03g20261117g'
branch_labels = depends_on = None


def upgrade():
    op.add_column('payluk_settlement_polls', sa.Column('phase', sa.String(16), nullable=False, server_default='escrow'))
    op.add_column('payluk_settlement_polls', sa.Column('record_phase', sa.String(16), nullable=False, server_default='escrow'))
    op.add_column('payluk_settlement_polls', sa.Column('escrow_record', sa.Text()))
    op.add_column('payluk_settlement_polls', sa.Column('escrow_digest', sa.String(64)))
    op.add_column('payluk_settlement_polls', sa.Column('escrow_observed_at', sa.DateTime(timezone=True)))
    op.drop_constraint('ck_payluk_settlement_poll_state', 'payluk_settlement_polls')
    op.create_check_constraint('ck_payluk_settlement_poll_state', 'payluk_settlement_polls',
        "state IN ('ready','reading','review') AND attempts>=0 AND phase IN ('escrow','payment') AND record_phase IN ('escrow','payment')")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_settlement_polls WHERE record_phase='payment' OR phase='payment')
        THEN RAISE EXCEPTION 'Payment monitoring evidence must be retained'; END IF; END $$;""")
    op.drop_constraint('ck_payluk_settlement_poll_state', 'payluk_settlement_polls')
    op.create_check_constraint('ck_payluk_settlement_poll_state', 'payluk_settlement_polls',
        "state IN ('ready','reading','review') AND attempts>=0")
    for column in ['escrow_observed_at', 'escrow_digest', 'escrow_record', 'record_phase', 'phase']:
        op.drop_column('payluk_settlement_polls', column)
