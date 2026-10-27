"""Frozen paid fulfilment scope, promise deadlines and guarded activity."""

from alembic import op

revision = "t02a20261026a"
down_revision = "t01a20261026a"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_order_fulfilments (
      order_id UUID PRIMARY KEY REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      attempt_id UUID NOT NULL UNIQUE REFERENCES commerce_payment_attempts(id) ON DELETE CASCADE,
      method VARCHAR(16) NOT NULL CHECK(method IN ('pickup','delivery')),
      state VARCHAR(24) NOT NULL CHECK(state IN ('preparing','packed','dispatched')),
      revision INT NOT NULL CHECK(revision>=0), paid_at TIMESTAMPTZ NOT NULL,
      action_due_at TIMESTAMPTZ NOT NULL CHECK(action_due_at>paid_at AND EXTRACT(EPOCH FROM action_due_at-paid_at)<=604800),
      terms JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL)""")
    op.execute(
        "CREATE INDEX ix_order_fulfilment_due ON commerce_order_fulfilments(state,action_due_at,order_id)"
    )
    op.execute("""CREATE TABLE commerce_fulfilment_items (
      order_id UUID NOT NULL REFERENCES commerce_order_fulfilments(order_id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      quantity NUMERIC(24,6) NOT NULL CHECK(quantity>0 AND quantity<=1000000000000), PRIMARY KEY(order_id,item_id))""")
    op.execute("""CREATE TABLE commerce_fulfilment_events (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_order_fulfilments(order_id) ON DELETE CASCADE,
      client_id UUID NOT NULL, kind VARCHAR(24) NOT NULL CHECK(kind IN ('payment_confirmed','packed','dispatched')),
      fingerprint VARCHAR(64) NOT NULL, data JSONB NOT NULL, occurred_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_fulfilment_command UNIQUE(order_id,client_id), CONSTRAINT uq_fulfilment_stage UNIQUE(order_id,kind))""")
    op.execute(
        "CREATE INDEX ix_commerce_fulfilment_events_order_id ON commerce_fulfilment_events(order_id)"
    )
    op.execute("""CREATE FUNCTION guard_order_fulfilment() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.state<>'preparing' OR NEW.revision<>0 OR NOT EXISTS(SELECT 1 FROM commerce_payment_attempts a JOIN commerce_checkout_orders o ON o.id=a.order_id WHERE a.id=NEW.attempt_id AND a.order_id=NEW.order_id AND a.state='confirmed' AND o.status='paid') THEN RAISE EXCEPTION 'Confirmed paid scope required'; END IF;
      ELSE
        IF (to_jsonb(NEW)-'state'-'revision') IS DISTINCT FROM (to_jsonb(OLD)-'state'-'revision') OR
          NEW.revision<>OLD.revision+1 OR NOT (
            (OLD.state='preparing' AND NEW.state='packed') OR
            (OLD.state='packed' AND NEW.state='dispatched' AND NEW.method='delivery')
          ) THEN RAISE EXCEPTION 'Invalid fulfilment mutation'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_fulfilment BEFORE INSERT OR UPDATE ON commerce_order_fulfilments FOR EACH ROW EXECUTE FUNCTION guard_order_fulfilment()"
    )
    op.execute("""CREATE FUNCTION guard_fulfilment_item() RETURNS trigger AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM commerce_ledger_items i JOIN commerce_order_fulfilments f ON f.order_id=i.order_id AND f.attempt_id=i.attempt_id WHERE i.id=NEW.item_id AND f.order_id=NEW.order_id AND i.quantity=NEW.quantity) THEN RAISE EXCEPTION 'Fulfilment item must match paid allocation'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_fulfilment_item BEFORE INSERT ON commerce_fulfilment_items FOR EACH ROW EXECUTE FUNCTION guard_fulfilment_item()"
    )
    op.execute(
        "CREATE TRIGGER protected_fulfilment_delete BEFORE DELETE ON commerce_order_fulfilments FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )
    for table in ["commerce_fulfilment_items", "commerce_fulfilment_events"]:
        op.execute(
            f"CREATE TRIGGER immutable_fulfilment_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )


def downgrade():
    op.execute(
        """DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_order_fulfilments) THEN RAISE EXCEPTION 'Reconcile populated fulfilment before rollback'; END IF; END $$"""
    )
    for table in [
        "commerce_fulfilment_events",
        "commerce_fulfilment_items",
        "commerce_order_fulfilments",
    ]:
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_fulfilment_item()")
    op.execute("DROP FUNCTION guard_order_fulfilment()")
