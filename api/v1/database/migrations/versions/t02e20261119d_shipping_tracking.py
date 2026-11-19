"""Authenticated shipping inbox and durable canonical tracking cursors."""

from alembic import op

revision = "t02e20261119d"
down_revision = "c03s20261119c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_shipping_booking_tracking_scope",
        "shipping_bookings",
        ["scope", "created_at"],
    )
    op.execute("""CREATE TABLE shipping_tracking_cursors (
        booking_id UUID PRIMARY KEY REFERENCES shipping_bookings(id),
        state VARCHAR(16) NOT NULL, due_at TIMESTAMPTZ NOT NULL,
        notified_at TIMESTAMPTZ, lease_id UUID, lease_until TIMESTAMPTZ,
        event_id UUID REFERENCES outbox_events(id), failures INTEGER NOT NULL DEFAULT 0,
        checked_at TIMESTAMPTZ, succeeded_at TIMESTAMPTZ,
        CONSTRAINT ck_shipping_tracking_cursor CHECK (state IN ('queued','reading','idle') AND failures>=0))""")
    op.create_index(
        "ix_shipping_tracking_due", "shipping_tracking_cursors", ["due_at", "state"]
    )
    op.execute("""CREATE TABLE shipping_webhook_intake (
        id UUID PRIMARY KEY, scope VARCHAR(64) NOT NULL, environment VARCHAR(8) NOT NULL,
        digest VARCHAR(64) NOT NULL, event VARCHAR(96) NOT NULL, provider_id VARCHAR(100),
        booking_id UUID REFERENCES shipping_bookings(id), state VARCHAR(16) NOT NULL,
        encrypted_payload TEXT NOT NULL, duplicates INTEGER NOT NULL DEFAULT 0,
        received_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL,
        CONSTRAINT uq_shipping_webhook_delivery UNIQUE(scope,digest),
        CONSTRAINT ck_shipping_webhook_state CHECK (state IN ('matched','unmatched','ignored') AND duplicates>=0))""")
    op.create_index(
        "ix_shipping_webhook_reference",
        "shipping_webhook_intake",
        ["scope", "provider_id"],
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM shipping_webhook_intake) OR EXISTS(SELECT 1 FROM shipping_tracking_cursors) THEN RAISE EXCEPTION 'Archive shipping tracking evidence before downgrade'; END IF; END $$"
    )
    op.drop_table("shipping_webhook_intake")
    op.drop_table("shipping_tracking_cursors")
    op.drop_index("ix_shipping_booking_tracking_scope", table_name="shipping_bookings")
