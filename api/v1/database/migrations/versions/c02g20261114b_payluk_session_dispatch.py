"""Durable checkout submission fence and encrypted session provenance."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = "c02g20261114b"
down_revision = "c02f20261114a"
branch_labels = depends_on = None


def upgrade():
    op.create_table("payluk_session_dispatches",
        sa.Column("attempt_id",pg.UUID(as_uuid=True),sa.ForeignKey("payluk_order_bindings.attempt_id",ondelete="RESTRICT"),primary_key=True),
        sa.Column("claim_id",pg.UUID(as_uuid=True),nullable=False),
        sa.Column("command_digest",sa.String(64),nullable=False),
        sa.Column("state",sa.String(16),nullable=False),
        sa.Column("encrypted_session",sa.Text()),
        sa.Column("submitted_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint("state IN ('submitting','created','unknown','rejected','review')",name="ck_payluk_session_state"),
        sa.CheckConstraint("state!='created' OR encrypted_session IS NOT NULL",name="ck_payluk_session_created"),
        sa.CheckConstraint("expires_at>submitted_at",name="ck_payluk_session_expiry"))
    op.create_index("ix_payluk_session_recovery","payluk_session_dispatches",["state","submitted_at"])


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_session_dispatches) THEN
        RAISE EXCEPTION 'Payluk session submission provenance must be retained';
      END IF;
    END $$;""")
    op.drop_table("payluk_session_dispatches")
