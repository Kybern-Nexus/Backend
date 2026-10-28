"""Item receipts and durable, blocked release reviews; no financial authority."""

from alembic import op

revision = "t03a20261027a"
down_revision = "t02b20261027b"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_receipt_confirmations (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id), handover_id UUID NOT NULL REFERENCES commerce_fulfilment_lifecycle(id) ON DELETE CASCADE,
      client_id UUID NOT NULL, fingerprint VARCHAR(64) NOT NULL, confirmed_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_receipt_command UNIQUE(order_id,client_id))""")
    op.execute(
        "CREATE INDEX ix_commerce_receipt_confirmations_order_id ON commerce_receipt_confirmations(order_id)"
    )
    op.execute("""CREATE TABLE commerce_receipt_items (
      receipt_id UUID NOT NULL REFERENCES commerce_receipt_confirmations(id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      quantity NUMERIC(24,6) NOT NULL CHECK(quantity>0 AND quantity<=1000000000000), PRIMARY KEY(receipt_id,item_id))""")
    op.execute("""CREATE TABLE commerce_release_reviews (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      source_id UUID NOT NULL, cause VARCHAR(16) NOT NULL CHECK(cause IN ('receipt','deadline')),
      blockers JSONB NOT NULL, reviewed_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_release_review_source UNIQUE(order_id,cause,source_id))""")
    op.execute(
        "CREATE INDEX ix_commerce_release_reviews_order_id ON commerce_release_reviews(order_id)"
    )
    for table in [
        "commerce_receipt_confirmations",
        "commerce_receipt_items",
        "commerce_release_reviews",
    ]:
        op.execute(
            f"CREATE TRIGGER immutable_receipt_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_receipt_header() RETURNS trigger AS $$ BEGIN
      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND buyer_id=NEW.buyer_id FOR UPDATE;
      IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.id=NEW.handover_id
        AND h.order_id=NEW.order_id AND h.kind='handover_verified' AND h.occurred_at<=NEW.confirmed_at)
        OR EXISTS(SELECT 1 FROM commerce_receipt_confirmations r WHERE r.order_id=NEW.order_id AND r.confirmed_at>NEW.confirmed_at)
        THEN RAISE EXCEPTION 'Verified owned handover and monotonic receipt time required'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_receipt_header BEFORE INSERT ON commerce_receipt_confirmations FOR EACH ROW EXECUTE FUNCTION guard_receipt_header()"
    )
    op.execute("""CREATE FUNCTION guard_receipt_scope() RETURNS trigger AS $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM commerce_receipt_confirmations r JOIN commerce_ledger_items i ON i.order_id=r.order_id
        JOIN commerce_fulfilment_items f ON f.order_id=r.order_id AND f.item_id=i.id
        JOIN commerce_fulfilment_lifecycle h ON h.id=r.handover_id
        WHERE r.id=NEW.receipt_id AND i.id=NEW.item_id AND (h.data->'item_ids') ? i.id::text
        AND NEW.quantity+COALESCE((SELECT SUM(ri.quantity) FROM commerce_receipt_items ri WHERE ri.item_id=i.id),0)<=f.quantity)
        THEN RAISE EXCEPTION 'Receipt must match paid handover scope'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_receipt_item BEFORE INSERT ON commerce_receipt_items FOR EACH ROW EXECUTE FUNCTION guard_receipt_scope()"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_handover_release_deadline ON persisted_deadlines((refs->>'handover_id')) WHERE event_type='commerce.release.review'"
    )
    # Existing genuine handovers gain the same original due time, never a new clock.
    op.execute("""INSERT INTO persisted_deadlines(id,event_id,event_type,refs,due_at,status,created_at)
      SELECT gen_random_uuid(),gen_random_uuid(),'commerce.release.review',
      jsonb_build_object('order_id',order_id::text,'handover_id',id::text),occurred_at+interval '72 hours','pending',now()
      FROM commerce_fulfilment_lifecycle WHERE kind='handover_verified'""")


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_receipt_confirmations) OR EXISTS(SELECT 1 FROM commerce_release_reviews) OR EXISTS(SELECT 1 FROM persisted_deadlines WHERE event_type='commerce.release.review' AND status<>'pending') THEN RAISE EXCEPTION 'Reconcile receipt history before rollback'; END IF; END $$"
    )
    op.execute(
        "DELETE FROM persisted_deadlines WHERE event_type='commerce.release.review' AND status='pending'"
    )
    op.execute("DROP INDEX uq_handover_release_deadline")
    op.drop_table("commerce_release_reviews")
    op.drop_table("commerce_receipt_items")
    op.drop_table("commerce_receipt_confirmations")
    op.execute("DROP FUNCTION guard_receipt_scope()")
    op.execute("DROP FUNCTION guard_receipt_header()")
