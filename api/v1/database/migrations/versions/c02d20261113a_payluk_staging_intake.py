"""Private staging customer ownership and authenticated durable notification intake."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "c02d20261113a"
down_revision = "r02a20261112a"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "payluk_customer_bindings",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("environment", sa.String(8), nullable=False),
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("profile_digest", sa.String(64), nullable=False),
        sa.Column("encrypted_profile", sa.Text(), nullable=False),
        sa.Column("consent_version", sa.String(96), nullable=False),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("customer_id", sa.String(24)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("environment", "merchant_id", "user_id", name="uq_payluk_binding_owner"),
        sa.UniqueConstraint("environment", "merchant_id", "customer_id", name="uq_payluk_binding_customer"),
        sa.CheckConstraint("environment='test' AND merchant_id>0", name="ck_payluk_binding_scope"),
        sa.CheckConstraint("state IN ('claimed','verified','review')", name="ck_payluk_binding_state"),
        sa.CheckConstraint("state!='verified' OR (customer_id IS NOT NULL AND verified_at IS NOT NULL)", name="ck_payluk_binding_verified"),
    )
    op.create_table(
        "payluk_webhook_intake",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("environment", sa.String(8), nullable=False),
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("event", sa.String(100), nullable=False),
        sa.Column("semantic_key", sa.String(64), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("environment", "merchant_id", "semantic_key", "payload_digest", name="uq_payluk_intake_delivery"),
        sa.CheckConstraint("environment='test' AND merchant_id>0", name="ck_payluk_intake_scope"),
        sa.CheckConstraint("state IN ('pending','ignored','review')", name="ck_payluk_intake_state"),
        sa.CheckConstraint("duplicates>=0", name="ck_payluk_intake_duplicates"),
    )
    op.create_index("ix_payluk_intake_pending", "payluk_webhook_intake", ["state", "created_at", "id"])
    op.create_index("ix_payluk_intake_semantic", "payluk_webhook_intake", ["environment", "merchant_id", "semantic_key"])


def downgrade():
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM payluk_customer_bindings)
             OR EXISTS (SELECT 1 FROM payluk_webhook_intake) THEN
            RAISE EXCEPTION 'Payluk provenance must be retained; rollback refused';
          END IF;
        END $$;
    """)
    op.drop_table("payluk_webhook_intake")
    op.drop_table("payluk_customer_bindings")
