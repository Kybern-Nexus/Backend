"""Exact pre-dispatch cancellation requests and immutable 24-hour decisions."""

from alembic import op

revision = "t04a20261028a"
down_revision = "t03g20261028g"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_cancellation_requests (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id), client_id UUID NOT NULL,
      fingerprint VARCHAR(64) NOT NULL, mode VARCHAR(24) NOT NULL, reason VARCHAR(500) NOT NULL,
      requested_at TIMESTAMPTZ NOT NULL, wait_until TIMESTAMPTZ,
      CONSTRAINT uq_cancellation_request_command UNIQUE(order_id,client_id),
      CONSTRAINT ck_cancellation_wait CHECK((mode='cancel_now' AND wait_until IS NULL)
       OR (mode='wait_for_seller' AND wait_until IS NOT NULL AND wait_until=requested_at+interval '24 hours')),
      CONSTRAINT ck_cancellation_reason CHECK(char_length(trim(reason)) BETWEEN 3 AND 500))
    """)
    op.execute(
        "CREATE INDEX ix_commerce_cancellation_requests_order_id ON commerce_cancellation_requests(order_id)"
    )
    op.execute("""CREATE TABLE commerce_cancellation_items (
      request_id UUID NOT NULL REFERENCES commerce_cancellation_requests(id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      quantity NUMERIC(24,6) NOT NULL, PRIMARY KEY(request_id,item_id),
      CONSTRAINT ck_cancellation_quantity CHECK(quantity>0 AND quantity<=1000000000000))""")
    op.execute("""CREATE TABLE commerce_cancellation_decisions (
      id UUID PRIMARY KEY,request_id UUID NOT NULL UNIQUE REFERENCES commerce_cancellation_requests(id) ON DELETE CASCADE,
      client_id UUID NOT NULL,kind VARCHAR(24) NOT NULL,occurred_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT ck_cancellation_decision CHECK(kind IN ('buyer_cancelled','wait_expired')))""")
    for table in ["requests", "items", "decisions"]:
        op.execute(
            f"CREATE TRIGGER immutable_cancellation_{table} BEFORE UPDATE OR DELETE ON commerce_cancellation_{table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_cancellation_scope() RETURNS trigger AS $$
    DECLARE oid UUID; capacity NUMERIC; already NUMERIC;
    BEGIN
      IF TG_TABLE_NAME='commerce_cancellation_requests' THEN
        PERFORM 1 FROM commerce_checkout_orders o JOIN commerce_order_fulfilments f ON f.order_id=o.id
          WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id AND o.status='paid'
          AND f.state<>'dispatched' AND NEW.requested_at>=f.paid_at
          AND NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.order_id=o.id AND h.kind IN ('handover_verified','cancel_requested'))
          FOR UPDATE OF o;
        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation requires owned paid order'; END IF;
      ELSIF TG_TABLE_NAME='commerce_cancellation_items' THEN
        SELECT r.order_id INTO oid FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id;
        PERFORM 1 FROM commerce_checkout_orders WHERE id=oid FOR UPDATE;
        SELECT quantity INTO capacity FROM commerce_ledger_items WHERE id=NEW.item_id AND order_id=oid;
        SELECT COALESCE(SUM(quantity),0) INTO already FROM commerce_cancellation_items WHERE item_id=NEW.item_id;
        IF capacity IS NULL OR NEW.quantity+already>capacity THEN RAISE EXCEPTION 'Cancellation quantity exceeds paid item scope'; END IF;
      ELSE
        PERFORM 1 FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id AND r.mode='wait_for_seller'
          AND NEW.occurred_at>=r.requested_at AND (NEW.kind<>'wait_expired' OR NEW.occurred_at>=r.wait_until);
        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation decision must follow the original wait'; END IF;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    for table in ["requests", "items", "decisions"]:
        op.execute(
            f"CREATE TRIGGER scoped_cancellation_{table} BEFORE INSERT ON commerce_cancellation_{table} FOR EACH ROW EXECUTE FUNCTION guard_cancellation_scope()"
        )
    op.execute(
        "CREATE UNIQUE INDEX uq_cancellation_wait_deadline ON persisted_deadlines((refs->>'request_id')) WHERE event_type='commerce.cancellation.expire'"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_cancellation_requests)
      OR EXISTS(SELECT 1 FROM persisted_deadlines WHERE event_type='commerce.cancellation.expire')
      THEN RAISE EXCEPTION 'Retain cancellation and deadline audit history'; END IF; END $$""")
    for table in ["decisions", "items", "requests"]:
        op.drop_table("commerce_cancellation_" + table)
    op.execute("DROP INDEX IF EXISTS uq_cancellation_wait_deadline")
    op.execute("DROP FUNCTION guard_cancellation_scope()")
