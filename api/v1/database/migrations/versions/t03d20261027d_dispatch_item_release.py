"""Durable payout watchdog leases and guarded item release evidence."""

from alembic import op

revision = "t03d20261027d"
down_revision = "t03c20261027c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_payout_dispatch (
      payout_id UUID PRIMARY KEY REFERENCES commerce_payout_requests(id) ON DELETE CASCADE,
      phase VARCHAR(24) NOT NULL CHECK(phase IN ('queued','running','waiting_provider','lookup_required','needs_review','completed')),
      attempts INT NOT NULL CHECK(attempts>=0), lease_id UUID, lease_until TIMESTAMPTZ,
      recovery_id UUID, updated_at TIMESTAMPTZ NOT NULL)""")
    op.execute("""CREATE TABLE commerce_item_releases (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL, event_id VARCHAR(200) NOT NULL, operation_id VARCHAR(200) NOT NULL,
      fingerprint VARCHAR(64) NOT NULL, coverage_version UUID NOT NULL,
      cumulative_quantity NUMERIC(24,6) NOT NULL, cumulative_minor BIGINT NOT NULL, amount_minor BIGINT NOT NULL,
      observed_at TIMESTAMPTZ NOT NULL, recorded_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_item_release_event UNIQUE(provider,event_id), CONSTRAINT uq_item_release_operation UNIQUE(provider,operation_id),
      CONSTRAINT ck_item_release_bounds CHECK(cumulative_quantity>0 AND cumulative_quantity<=1000000000000 AND cumulative_minor>=0 AND amount_minor>=0 AND cumulative_minor<=9007199254740991 AND amount_minor<=cumulative_minor))""")
    op.execute(
        "CREATE INDEX ix_commerce_item_releases_order_id ON commerce_item_releases(order_id)"
    )
    op.execute(
        "CREATE INDEX ix_commerce_item_releases_item_id ON commerce_item_releases(item_id)"
    )
    op.execute(
        "CREATE TRIGGER immutable_item_release BEFORE UPDATE OR DELETE ON commerce_item_releases FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )
    op.execute("""CREATE TABLE commerce_item_release_receipts (
      id UUID PRIMARY KEY, release_id UUID NOT NULL REFERENCES commerce_item_releases(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL, event_id VARCHAR(200) NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      CONSTRAINT uq_item_release_receipt_event UNIQUE(provider,event_id))""")
    op.execute(
        "CREATE TRIGGER immutable_item_release_receipt BEFORE UPDATE OR DELETE ON commerce_item_release_receipts FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )
    op.execute("""CREATE FUNCTION guard_item_release_scope() RETURNS trigger AS $$ BEGIN
      PERFORM 1 FROM commerce_ledger_items WHERE id=NEW.item_id FOR UPDATE;
      IF NOT EXISTS(SELECT 1 FROM commerce_ledger_items i JOIN commerce_payment_attempts a ON a.id=i.attempt_id
        WHERE i.id=NEW.item_id AND i.order_id=NEW.order_id AND a.provider=NEW.provider AND NEW.cumulative_quantity<=i.quantity AND NEW.cumulative_minor<=i.seller_net_minor)
        OR NEW.amount_minor<>NEW.cumulative_minor-COALESCE((SELECT MAX(x.cumulative_minor) FROM commerce_item_releases x WHERE x.item_id=NEW.item_id),0)
        OR EXISTS(SELECT 1 FROM commerce_item_releases r WHERE r.item_id=NEW.item_id AND (r.cumulative_quantity>=NEW.cumulative_quantity OR r.cumulative_minor>NEW.cumulative_minor OR r.observed_at>NEW.observed_at))
        THEN RAISE EXCEPTION 'Invalid item release scope or cumulative history'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_item_release BEFORE INSERT ON commerce_item_releases FOR EACH ROW EXECUTE FUNCTION guard_item_release_scope()"
    )
    # Old internally reserved requests gain work without restarting any bank call.
    op.execute("""INSERT INTO outbox_events(id,event_type,schema_version,refs,status,available_at,created_at,publish_attempts,handler_attempts,max_attempts)
      SELECT gen_random_uuid(),'commerce.payout.execute',1,jsonb_build_object('payout_id',id::text),'pending',now(),now(),0,0,5
      FROM commerce_payout_requests WHERE state IN ('requested','submitting','unknown','pending')""")


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_item_releases) OR EXISTS(SELECT 1 FROM commerce_payout_dispatch) OR EXISTS(SELECT 1 FROM outbox_events WHERE event_type IN ('commerce.payout.execute','commerce.payout.recover')) THEN RAISE EXCEPTION 'Reconcile item releases and payout dispatch before rollback'; END IF; END $$"
    )
    op.drop_table("commerce_item_release_receipts")
    op.drop_table("commerce_item_releases")
    op.drop_table("commerce_payout_dispatch")
    op.execute("DROP FUNCTION guard_item_release_scope()")
