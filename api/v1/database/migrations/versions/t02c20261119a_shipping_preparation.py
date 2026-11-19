"""Encrypted shipping sandbox address/rate preparations and account pacing."""
from alembic import op

revision = 't02c20261119a'
down_revision = 'c03r20261118r'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE shipping_sandbox_operations (
      id UUID PRIMARY KEY, actor_id UUID NOT NULL REFERENCES users(id),
      store_id UUID NOT NULL REFERENCES stores(id), client_id UUID NOT NULL,
      kind VARCHAR(16) NOT NULL, scope VARCHAR(64) NOT NULL, digest VARCHAR(64) NOT NULL,
      state VARCHAR(16) NOT NULL, encrypted_request TEXT NOT NULL, encrypted_response TEXT,
      created_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_shipping_sandbox_command UNIQUE(actor_id,client_id),
      CONSTRAINT ck_shipping_sandbox_operation CHECK(kind IN ('address','quote') AND state IN ('submitting','complete','unknown','rejected','review')),
      CONSTRAINT ck_shipping_sandbox_evidence CHECK(expires_at>created_at AND (state!='complete' OR encrypted_response IS NOT NULL))
    )
    """)
    op.execute("""
    CREATE TABLE shipping_provider_budgets (
      scope VARCHAR(64) PRIMARY KEY, next_at TIMESTAMPTZ NOT NULL,
      lease_id UUID, lease_until TIMESTAMPTZ, categories JSONB, categories_until TIMESTAMPTZ
    )
    """)
    op.create_index('ix_shipping_sandbox_owner', 'shipping_sandbox_operations',['actor_id','created_at'])


def downgrade():
    op.execute("DO $$ BEGIN IF EXISTS(SELECT 1 FROM shipping_sandbox_operations) THEN RAISE EXCEPTION 'Archive shipping evidence before downgrade'; END IF; END $$")
    op.drop_table('shipping_sandbox_operations')
    op.drop_table('shipping_provider_budgets')
