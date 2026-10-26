"""Internal stock reservation lifecycle and immutable event history."""

from alembic import op

revision = "c02a20261026a"
down_revision = "c01h20261026h"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_stock_reservations (
      id UUID PRIMARY KEY, agreement_id UUID NOT NULL UNIQUE REFERENCES negotiation_agreements(id),
      variant_id UUID NOT NULL REFERENCES catalog_variants(id) ON DELETE CASCADE,
      quantity_base NUMERIC(24,6) NOT NULL CHECK(quantity_base>0 AND quantity_base<=1000000000000),
      state VARCHAR(16) NOT NULL CHECK(state IN ('active','released','expired')),
      created_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL CHECK(expires_at>created_at))""")
    op.execute(
        "CREATE INDEX ix_stock_reservation_due ON commerce_stock_reservations(state,expires_at,id)"
    )
    op.execute("""CREATE TABLE commerce_stock_reservation_events (
      id UUID PRIMARY KEY, reservation_id UUID NOT NULL REFERENCES commerce_stock_reservations(id) ON DELETE CASCADE,
      kind VARCHAR(16) NOT NULL CHECK(kind IN ('created','released','expired')),
      reserved_after NUMERIC(24,6) NOT NULL CHECK(reserved_after>=0), created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_stock_reservation_event UNIQUE(reservation_id,kind))""")
    op.execute("""CREATE FUNCTION guard_stock_reservation() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'state') IS DISTINCT FROM (to_jsonb(OLD)-'state') OR
        (NEW.state<>OLD.state AND NOT (OLD.state='active' AND NEW.state IN ('released','expired'))) THEN
        RAISE EXCEPTION 'Invalid stock reservation mutation'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_stock_reservation BEFORE UPDATE ON commerce_stock_reservations FOR EACH ROW EXECUTE FUNCTION guard_stock_reservation()"
    )
    op.execute("""CREATE FUNCTION guard_stock_reservation_event() RETURNS trigger AS $$ BEGIN
      IF TG_OP='UPDATE' OR pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Stock reservation events are immutable'; END IF;
      RETURN OLD; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_stock_reservation_event BEFORE UPDATE OR DELETE ON commerce_stock_reservation_events FOR EACH ROW EXECUTE FUNCTION guard_stock_reservation_event()"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_stock_reservations)
      THEN RAISE EXCEPTION 'Export and reconcile reservations before downgrade'; END IF; END $$""")
    op.drop_table("commerce_stock_reservation_events")
    op.drop_table("commerce_stock_reservations")
    op.execute("DROP FUNCTION guard_stock_reservation_event()")
    op.execute("DROP FUNCTION guard_stock_reservation()")
