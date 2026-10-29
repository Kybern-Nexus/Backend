"""Immutable packing checks for affected-line fulfilment and exact handover scope."""

from alembic import op

revision = "t04g20261029g"
down_revision = "t04f20261029f"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_packing_scopes (
      id UUID PRIMARY KEY,order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,scope_version UUID NOT NULL,quantities JSONB NOT NULL,
      sequence INTEGER NOT NULL CHECK(sequence>0),occurred_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_packing_scope_command UNIQUE(order_id,client_id),CONSTRAINT uq_packing_scope_sequence UNIQUE(order_id,sequence))""")
    op.execute(
        "CREATE INDEX ix_commerce_packing_scopes_order_id ON commerce_packing_scopes(order_id)"
    )
    op.execute("""CREATE FUNCTION guard_packing_scope() RETURNS trigger AS $$
    DECLARE row_item RECORD;expected NUMERIC;represented INT=0;
    BEGIN
      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND status='paid' FOR UPDATE;
      IF NOT FOUND OR NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_packing_scopes WHERE order_id=NEW.order_id),0)+1
        OR jsonb_typeof(NEW.quantities) IS DISTINCT FROM 'object' OR NEW.quantities='{}'::jsonb
        OR EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle WHERE order_id=NEW.order_id AND kind IN ('handover_verified','cancel_requested'))
        THEN RAISE EXCEPTION 'Packing requires current owned paid item scope'; END IF;
      FOR row_item IN SELECT id,quantity FROM commerce_ledger_items WHERE order_id=NEW.order_id LOOP
        SELECT row_item.quantity-COALESCE((SELECT sum(quantity) FROM commerce_cancellation_items WHERE item_id=row_item.id AND commerce_cancellation_active(request_id)),0) INTO expected;
        IF expected>0 THEN
          represented=represented+1;
          IF (NEW.quantities->>row_item.id::text)::numeric IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Packing quantity mismatch'; END IF;
        ELSIF NEW.quantities ? row_item.id::text THEN RAISE EXCEPTION 'Held items cannot be packed'; END IF;
      END LOOP;
      IF represented<>(SELECT count(*) FROM jsonb_object_keys(NEW.quantities)) THEN RAISE EXCEPTION 'Unknown packing item'; END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_packing_scope BEFORE INSERT ON commerce_packing_scopes FOR EACH ROW EXECUTE FUNCTION guard_packing_scope()"
    )
    op.execute(
        "CREATE TRIGGER immutable_packing_scope BEFORE UPDATE OR DELETE ON commerce_packing_scopes FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )


def downgrade():
    op.execute(
        """DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_packing_scopes) THEN RAISE EXCEPTION 'Retain exact physical packing audit'; END IF; END $$"""
    )
    op.drop_table("commerce_packing_scopes")
    op.execute("DROP FUNCTION guard_packing_scope()")
