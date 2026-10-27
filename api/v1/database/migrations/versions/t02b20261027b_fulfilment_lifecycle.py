"""Durable readiness, deadline decisions and private handover budgets."""

from alembic import op

revision = "t02b20261027b"
down_revision = "t02a20261026a"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_fulfilment_controls (
      order_id UUID PRIMARY KEY REFERENCES commerce_order_fulfilments(order_id) ON DELETE CASCADE,
      revision INT NOT NULL DEFAULT 0 CHECK(revision>=0), code_digest VARCHAR(64),
      code_expires_at TIMESTAMPTZ, code_issued_at TIMESTAMPTZ,
      failed_attempts INT NOT NULL DEFAULT 0 CHECK(failed_attempts>=0), verify_locked_until TIMESTAMPTZ)""")
    op.execute("""CREATE TABLE commerce_fulfilment_lifecycle (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_order_fulfilments(order_id) ON DELETE CASCADE,
      client_id UUID NOT NULL, sequence INT NOT NULL CHECK(sequence>0), kind VARCHAR(32) NOT NULL CHECK(kind IN
      ('ready','notice','extension_proposed','extension_accepted','extension_declined','cancel_requested','code_issued','handover_verified')),
      fingerprint VARCHAR(64) NOT NULL, data JSONB NOT NULL, occurred_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_fulfilment_lifecycle_command UNIQUE(order_id,client_id), UNIQUE(order_id,sequence))""")
    op.execute(
        "CREATE INDEX ix_commerce_fulfilment_lifecycle_order_id ON commerce_fulfilment_lifecycle(order_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_fulfilment_once ON commerce_fulfilment_lifecycle(order_id,kind) WHERE kind IN ('ready','notice','cancel_requested','handover_verified')"
    )
    op.execute(
        "CREATE TRIGGER immutable_fulfilment_lifecycle BEFORE UPDATE OR DELETE ON commerce_fulfilment_lifecycle FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle) THEN RAISE EXCEPTION 'Reconcile fulfilment lifecycle before rollback'; END IF; END $$"
    )
    op.drop_table("commerce_fulfilment_lifecycle")
    op.drop_table("commerce_fulfilment_controls")
