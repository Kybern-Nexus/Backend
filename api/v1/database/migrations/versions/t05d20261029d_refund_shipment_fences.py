"""Refunded quantities cannot be packed or race a physical handover."""

from alembic import op

revision = "t05d20261029d"
down_revision = "t05c20261029c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_packing_scope() RETURNS trigger AS $$\n    DECLARE row_item RECORD;expected NUMERIC;represented INT=0;\n    BEGIN\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND status='paid' FOR UPDATE;\n      IF NOT FOUND OR NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_packing_scopes WHERE order_id=NEW.order_id),0)+1\n        OR jsonb_typeof(NEW.quantities) IS DISTINCT FROM 'object' OR NEW.quantities='{}'::jsonb\n        OR EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle WHERE order_id=NEW.order_id AND kind IN ('handover_verified','cancel_requested'))\n        THEN RAISE EXCEPTION 'Packing requires current owned paid item scope'; END IF;\n      FOR row_item IN SELECT id,quantity FROM commerce_ledger_items WHERE order_id=NEW.order_id LOOP\n        SELECT row_item.quantity-COALESCE((SELECT sum(quantity) FROM commerce_cancellation_items WHERE item_id=row_item.id AND commerce_cancellation_active(request_id)),0)-COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=row_item.id AND outcome='refunded' AND source_kind<>'cancellation'),0) INTO expected;\n        IF expected>0 THEN\n          represented=represented+1;\n          IF (NEW.quantities->>row_item.id::text)::numeric IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Packing quantity mismatch'; END IF;\n        ELSIF NEW.quantities ? row_item.id::text THEN RAISE EXCEPTION 'Held items cannot be packed'; END IF;\n      END LOOP;\n      IF represented<>(SELECT count(*) FROM jsonb_object_keys(NEW.quantities)) THEN RAISE EXCEPTION 'Unknown packing item'; END IF;\n      RETURN NEW;\n    END; $$ LANGUAGE plpgsql"
    )
    op.execute(
        "CREATE FUNCTION guard_refund_handover() RETURNS trigger AS $$ DECLARE packed JSONB; row_item RECORD; expected NUMERIC; BEGIN\n IF (TG_TABLE_NAME='commerce_fulfilment_events' AND NEW.kind<>'dispatched') OR (TG_TABLE_NAME='commerce_fulfilment_lifecycle' AND NEW.kind<>'handover_verified') THEN RETURN NEW; END IF;\n PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id FOR UPDATE;\n IF TG_TABLE_NAME='commerce_fulfilment_lifecycle' AND EXISTS(SELECT 1 FROM commerce_fulfilment_events WHERE order_id=NEW.order_id AND kind='dispatched') THEN RETURN NEW; END IF;\n IF EXISTS(SELECT 1 FROM commerce_refund_operations r CROSS JOIN LATERAL jsonb_array_elements(r.plan->'items') line WHERE r.order_id=NEW.order_id AND r.bank_paid_at IS NULL AND r.state IN ('prepared','submitting','unknown','pending','failed','needs_review') AND (line->>'refund_quantity')::numeric>0) THEN RAISE EXCEPTION 'Resolve pending refund before physical handover'; END IF;\n IF EXISTS(SELECT 1 FROM commerce_after_sale_settlements WHERE order_id=NEW.order_id AND outcome='refunded' AND source_kind<>'cancellation' AND quantity>0) THEN\n  SELECT quantities INTO packed FROM commerce_packing_scopes WHERE order_id=NEW.order_id ORDER BY sequence DESC LIMIT 1;\n  FOR row_item IN SELECT id,quantity FROM commerce_ledger_items WHERE order_id=NEW.order_id LOOP\n   expected=row_item.quantity-COALESCE((SELECT sum(quantity) FROM commerce_cancellation_items WHERE item_id=row_item.id AND commerce_cancellation_active(request_id)),0)-COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=row_item.id AND outcome='refunded' AND source_kind<>'cancellation'),0);\n   IF COALESCE((packed->>row_item.id::text)::numeric,0)<>expected THEN RAISE EXCEPTION 'Review final refunded packing scope'; END IF;\n  END LOOP;\n END IF;\n RETURN NEW; END; $$ LANGUAGE plpgsql"
    )
    op.execute(
        "CREATE TRIGGER refund_dispatch BEFORE INSERT ON commerce_fulfilment_events FOR EACH ROW EXECUTE FUNCTION guard_refund_handover()"
    )
    op.execute(
        "CREATE TRIGGER refund_pickup BEFORE INSERT ON commerce_fulfilment_lifecycle FOR EACH ROW EXECUTE FUNCTION guard_refund_handover()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_after_sale_settlements WHERE outcome='refunded' AND quantity>0) THEN RAISE EXCEPTION 'Retain refunded shipment guards'; END IF; END $$"
    )
    op.execute("DROP TRIGGER refund_dispatch ON commerce_fulfilment_events")
    op.execute("DROP TRIGGER refund_pickup ON commerce_fulfilment_lifecycle")
    op.execute("DROP FUNCTION guard_refund_handover()")
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_packing_scope() RETURNS trigger AS $$\n    DECLARE row_item RECORD;expected NUMERIC;represented INT=0;\n    BEGIN\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND status='paid' FOR UPDATE;\n      IF NOT FOUND OR NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_packing_scopes WHERE order_id=NEW.order_id),0)+1\n        OR jsonb_typeof(NEW.quantities) IS DISTINCT FROM 'object' OR NEW.quantities='{}'::jsonb\n        OR EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle WHERE order_id=NEW.order_id AND kind IN ('handover_verified','cancel_requested'))\n        THEN RAISE EXCEPTION 'Packing requires current owned paid item scope'; END IF;\n      FOR row_item IN SELECT id,quantity FROM commerce_ledger_items WHERE order_id=NEW.order_id LOOP\n        SELECT row_item.quantity-COALESCE((SELECT sum(quantity) FROM commerce_cancellation_items WHERE item_id=row_item.id AND commerce_cancellation_active(request_id)),0) INTO expected;\n        IF expected>0 THEN\n          represented=represented+1;\n          IF (NEW.quantities->>row_item.id::text)::numeric IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Packing quantity mismatch'; END IF;\n        ELSIF NEW.quantities ? row_item.id::text THEN RAISE EXCEPTION 'Held items cannot be packed'; END IF;\n      END LOOP;\n      IF represented<>(SELECT count(*) FROM jsonb_object_keys(NEW.quantities)) THEN RAISE EXCEPTION 'Unknown packing item'; END IF;\n      RETURN NEW;\n    END; $$ LANGUAGE plpgsql"
    )
