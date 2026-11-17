"""Immutable staging re-verification maintenance audit; no financial authority."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = 'c03d20261117d'
down_revision = 'c03c20261117c'
branch_labels = depends_on = None


def upgrade():
    op.create_table('payluk_reverification_audit',
        sa.Column('command_id', pg.UUID(as_uuid=True), primary_key=True),
        sa.Column('command_digest', sa.String(64), nullable=False),
        sa.Column('attempt_id', pg.UUID(as_uuid=True), nullable=False),
        sa.Column('operator_ref', sa.String(80), nullable=False),
        sa.Column('reason', sa.String(40), nullable=False),
        sa.Column('credential_scope', sa.String(64), nullable=False),
        sa.Column('context_digest', sa.String(64), nullable=False),
        sa.Column('old_generation', pg.UUID(as_uuid=True), nullable=False),
        sa.Column('new_generation', pg.UUID(as_uuid=True), nullable=False),
        sa.Column('old_state', sa.String(16), nullable=False),
        sa.Column('old_reason', sa.String(40)),
        sa.Column('old_verified_at', sa.DateTime(timezone=True)),
        sa.Column('old_evidence_digest', sa.String(64)),
        sa.Column('old_encrypted_evidence', sa.Text()),
        sa.Column('old_delivery_event_id', pg.UUID(as_uuid=True)),
        sa.Column('old_application_generation', pg.UUID(as_uuid=True)),
        sa.Column('old_application_state', sa.String(16)),
        sa.Column('old_application_reason', sa.String(40)),
        sa.Column('old_application_event_id', pg.UUID(as_uuid=True)),
        sa.Column('old_application_evidence_digest', sa.String(64)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('attempt_id', 'new_generation', name='uq_payluk_reverification_generation'))
    op.create_index('ix_payluk_reverification_audit_attempt_id', 'payluk_reverification_audit', ['attempt_id'])
    op.execute("""CREATE FUNCTION guard_payluk_reverification_audit() RETURNS trigger AS $$
      BEGIN RAISE EXCEPTION 'Payluk re-verification audit is immutable'; END;
      $$ LANGUAGE plpgsql""")
    op.execute('CREATE TRIGGER immutable_payluk_reverification_audit BEFORE UPDATE OR DELETE ON payluk_reverification_audit FOR EACH ROW EXECUTE FUNCTION guard_payluk_reverification_audit()')


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_reverification_audit) THEN
        RAISE EXCEPTION 'Payluk re-verification audit must be retained';
      END IF;
    END $$;""")
    op.drop_table('payluk_reverification_audit')
    op.execute('DROP FUNCTION guard_payluk_reverification_audit()')
