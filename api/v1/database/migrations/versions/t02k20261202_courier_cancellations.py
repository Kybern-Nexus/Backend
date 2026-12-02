"""Submit-once scheduled courier cancellations, independent of refund authority."""

from alembic import op

revision = "t02k20261202"
down_revision = "c02c20261126c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE shipping_cancellations (
      booking_id UUID PRIMARY KEY REFERENCES shipping_bookings(id) ON DELETE CASCADE,
      order_id UUID NOT NULL, scope VARCHAR(64) NOT NULL, provider_id VARCHAR(100) NOT NULL,
      state VARCHAR(16) NOT NULL, reason VARCHAR(64) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL, submitted_at TIMESTAMPTZ, checked_at TIMESTAMPTZ,
      CONSTRAINT ck_shipping_cancellation_state CHECK (state IN ('submitting','waiting','unknown','confirmed','review')),
      CONSTRAINT ck_shipping_cancellation_fence CHECK (state NOT IN ('submitting','waiting','unknown') OR submitted_at IS NOT NULL)
    )""")
    op.create_index(
        "ix_shipping_cancellation_scope", "shipping_cancellations", ["scope", "state"]
    )
    op.execute("""CREATE FUNCTION guard_shipping_cancellation() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='INSERT' THEN
        IF NOT EXISTS (SELECT 1 FROM shipping_bookings b WHERE b.id=NEW.booking_id
          AND b.order_id=NEW.order_id AND b.scope=NEW.scope AND b.provider_id=NEW.provider_id)
        THEN RAISE EXCEPTION 'Cancellation must bind to its original order label'; END IF;
      ELSE
        IF ROW(NEW.booking_id,NEW.order_id,NEW.scope,NEW.provider_id,NEW.created_at,NEW.submitted_at)
           IS DISTINCT FROM ROW(OLD.booking_id,OLD.order_id,OLD.scope,OLD.provider_id,OLD.created_at,OLD.submitted_at)
        THEN RAISE EXCEPTION 'Cancellation submission fence is immutable'; END IF;
      END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER shipping_cancellation_guard BEFORE INSERT OR UPDATE ON shipping_cancellations FOR EACH ROW EXECUTE FUNCTION guard_shipping_cancellation()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM shipping_cancellations) THEN RAISE EXCEPTION 'Archive courier cancellation history before downgrade'; END IF; END $$"
    )
    op.drop_table("shipping_cancellations")
    op.execute("DROP FUNCTION guard_shipping_cancellation()")
