"""Persist sandbox checkout submission before provider escrow creation."""
from alembic import op

revision = 'c03r20261118r'
down_revision = 'c03q20261118q'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE payluk_sandbox_checkouts (
      order_id UUID PRIMARY KEY REFERENCES commerce_checkout_orders(id),
      client_id UUID NOT NULL, context_digest VARCHAR(64) NOT NULL,
      credential_scope VARCHAR(64) NOT NULL, state VARCHAR(16) NOT NULL,
      encrypted_response TEXT, attempt_id UUID REFERENCES commerce_payment_attempts(id),
      created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT ck_payluk_sandbox_state CHECK(state IN ('submitting','received','bound','unknown','review'))
    )
    """)


def downgrade():
    op.execute("DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_sandbox_checkouts) THEN RAISE EXCEPTION 'Archive sandbox checkout evidence before downgrade'; END IF; END $$")
    op.drop_table('payluk_sandbox_checkouts')
