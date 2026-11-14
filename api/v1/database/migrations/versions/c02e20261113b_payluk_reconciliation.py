"""Leased canonical reads, durable recovery and per-account request budgets."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "c02e20261113b"
down_revision = "c02d20261113a"
branch_labels = depends_on = None


def upgrade():
    op.drop_constraint("ck_payluk_intake_state", "payluk_webhook_intake", type_="check")
    op.create_check_constraint("ck_payluk_intake_state", "payluk_webhook_intake", "state IN ('pending','ignored','review','verified')")
    op.create_table(
        "payluk_verifications",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("intake_id", pg.UUID(as_uuid=True), sa.ForeignKey("payluk_webhook_intake.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_id", pg.UUID(as_uuid=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("recovery_id", pg.UUID(as_uuid=True), sa.ForeignKey("persisted_deadlines.id", ondelete="RESTRICT")),
        sa.Column("encrypted_canonical", sa.Text()),
        sa.Column("canonical_digest", sa.String(64)),
        sa.Column("reason", sa.String(40)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("state IN ('queued','running','retry','verified','review','dead')", name="ck_payluk_verification_state"),
        sa.CheckConstraint("attempts>=0", name="ck_payluk_verification_attempts"),
    )
    op.create_index("ix_payluk_verification_state", "payluk_verifications", ["state", "updated_at"])
    op.create_table(
        "payluk_api_budgets",
        sa.Column("merchant_id", sa.BigInteger(), primary_key=True),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_id", pg.UUID(as_uuid=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.CheckConstraint("merchant_id>0", name="ck_payluk_budget_scope"),
    )


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_verifications) OR EXISTS(SELECT 1 FROM payluk_webhook_intake WHERE state='verified') THEN
        RAISE EXCEPTION 'Payluk verification provenance must be retained';
      END IF;
    END $$;""")
    op.drop_table("payluk_api_budgets")
    op.drop_table("payluk_verifications")
    op.drop_constraint("ck_payluk_intake_state", "payluk_webhook_intake", type_="check")
    op.create_check_constraint("ck_payluk_intake_state", "payluk_webhook_intake", "state IN ('pending','ignored','review')")
