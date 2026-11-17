"""Indexed canonical settlement evidence; encrypted history requires explicit backfill."""
from alembic import op
import sqlalchemy as sa
revision = 'c03e20261117e'
down_revision = 'c03d20261117d'
branch_labels = depends_on = None


def upgrade():
    op.add_column('payluk_verifications', sa.Column('settlement_projection_version', sa.Integer()))
    op.add_column('payluk_verifications', sa.Column('settlement_escrow_id', sa.String(24)))
    op.add_column('payluk_verifications', sa.Column('settlement_reference', sa.String(100)))
    op.add_column('payluk_verifications', sa.Column('settlement_adverse', sa.Integer()))
    op.create_check_constraint('ck_payluk_settlement_projection', 'payluk_verifications',
        'settlement_projection_version IS NULL OR (settlement_projection_version=1 AND settlement_adverse IN (0,1) AND settlement_adverse IS NOT NULL)')
    op.create_index('ix_payluk_settlement_escrow', 'payluk_verifications', ['settlement_escrow_id', 'settlement_adverse'])
    op.create_index('ix_payluk_settlement_reference', 'payluk_verifications', ['settlement_reference', 'settlement_adverse'])
    op.create_index('ix_payluk_settlement_unprojected', 'payluk_verifications', ['intake_id'],
        postgresql_where=sa.text("state='verified' AND settlement_projection_version IS NULL"))


def downgrade():
    op.drop_index('ix_payluk_settlement_unprojected', table_name='payluk_verifications')
    op.drop_index('ix_payluk_settlement_reference', table_name='payluk_verifications')
    op.drop_index('ix_payluk_settlement_escrow', table_name='payluk_verifications')
    op.drop_constraint('ck_payluk_settlement_projection', 'payluk_verifications')
    for column in ['settlement_adverse', 'settlement_reference', 'settlement_escrow_id', 'settlement_projection_version']:
        op.drop_column('payluk_verifications', column)
