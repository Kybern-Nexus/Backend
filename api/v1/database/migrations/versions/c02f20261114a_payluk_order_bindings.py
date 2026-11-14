"""Retain backend payment/customer/quote/escrow binding provenance."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "c02f20261114a"
down_revision = "c02e20261113b"
branch_labels = depends_on = None


def upgrade():
    op.create_table("payluk_order_bindings",
        sa.Column("attempt_id",pg.UUID(as_uuid=True),sa.ForeignKey("commerce_payment_attempts.id",ondelete="RESTRICT"),primary_key=True),
        sa.Column("merchant_id",sa.BigInteger(),nullable=False),
        sa.Column("environment",sa.String(8),nullable=False),
        sa.Column("escrow_id",sa.String(24),nullable=False),
        sa.Column("buyer_binding_id",pg.UUID(as_uuid=True),sa.ForeignKey("payluk_customer_bindings.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("seller_binding_id",pg.UUID(as_uuid=True),sa.ForeignKey("payluk_customer_bindings.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("credential_scope",sa.String(64),nullable=False),
        sa.Column("context_digest",sa.String(64),nullable=False),
        sa.Column("encrypted_context",sa.Text(),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint("environment","merchant_id","escrow_id",name="uq_payluk_order_escrow"),
        sa.CheckConstraint("environment='test' AND merchant_id>0",name="ck_payluk_order_scope"),
        sa.CheckConstraint("buyer_binding_id!=seller_binding_id",name="ck_payluk_order_parties"))


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM payluk_order_bindings) THEN
        RAISE EXCEPTION 'Payluk order binding provenance must be retained';
      END IF;
    END $$;""")
    op.drop_table("payluk_order_bindings")
