"""Fenced sandbox label booking and retained canonical lookup observations."""

from alembic import op

revision = "t02d20261119b"
down_revision = "t02c20261119a"
branch_labels = None
depends_on = None


def upgrade():
    op.rename_table("shipping_sandbox_operations", "shipping_operations")
    op.execute(
        "ALTER TABLE shipping_operations ADD COLUMN environment VARCHAR(8) NOT NULL DEFAULT 'sandbox'"
    )
    op.execute("""CREATE TABLE shipping_bookings (
      id UUID PRIMARY KEY, environment VARCHAR(8) NOT NULL, quote_id UUID NOT NULL UNIQUE REFERENCES shipping_operations(id),
      actor_id UUID NOT NULL REFERENCES users(id), store_id UUID NOT NULL REFERENCES stores(id),
      client_id UUID NOT NULL, option_id UUID NOT NULL, scope VARCHAR(64) NOT NULL,
      digest VARCHAR(64) NOT NULL, state VARCHAR(16) NOT NULL, provider_id VARCHAR(100),
      encrypted_request TEXT NOT NULL, encrypted_response TEXT, encrypted_latest TEXT,
      read_claim UUID, created_at TIMESTAMPTZ NOT NULL, checked_at TIMESTAMPTZ,
      CONSTRAINT uq_shipping_sandbox_shipment UNIQUE(scope,provider_id),
      CONSTRAINT uq_shipping_booking_command UNIQUE(actor_id,client_id),
      CONSTRAINT ck_shipping_booking_state CHECK(state IN ('submitting','submitted','verified','unknown','rejected','review'))
    )""")
    op.execute("""CREATE TABLE shipping_booking_reads (
      id UUID PRIMARY KEY, booking_id UUID NOT NULL REFERENCES shipping_bookings(id),
      created_at TIMESTAMPTZ NOT NULL, outcome VARCHAR(16) NOT NULL, encrypted_response TEXT
    )""")
    op.create_index(
        "ix_shipping_booking_owner", "shipping_bookings", ["actor_id", "created_at"]
    )
    op.create_index(
        "ix_shipping_booking_reads",
        "shipping_booking_reads",
        ["booking_id", "created_at"],
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM shipping_bookings) THEN RAISE EXCEPTION 'Archive shipping bookings before downgrade'; END IF; END $$"
    )
    op.drop_table("shipping_booking_reads")
    op.drop_table("shipping_bookings")
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM shipping_operations WHERE environment<>'sandbox') THEN RAISE EXCEPTION 'Archive live shipping evidence before downgrade'; END IF; END $$"
    )
    op.drop_column("shipping_operations", "environment")
    op.rename_table("shipping_operations", "shipping_sandbox_operations")
