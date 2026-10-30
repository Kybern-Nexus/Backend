"""Exact refund sources for authenticated deadline cancellations, including legacy intents."""

from alembic import op

revision = "t05g20261029g"
down_revision = "t05f20261029f"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE commerce_cancellation_requests ADD COLUMN deadline_event_id UUID REFERENCES commerce_fulfilment_lifecycle(id)"
    )
    op.execute(
        "CREATE INDEX ix_commerce_cancellation_requests_deadline_event_id ON commerce_cancellation_requests(deadline_event_id)"
    )
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_cancellation_scope() RETURNS trigger AS $$\n    DECLARE oid UUID; capacity NUMERIC; already NUMERIC;\n    BEGIN\n      IF TG_TABLE_NAME='commerce_cancellation_requests' THEN\n        PERFORM 1 FROM commerce_checkout_orders o JOIN commerce_order_fulfilments f ON f.order_id=o.id\n          WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id AND o.status='paid'\n          AND f.state<>'dispatched' AND NEW.requested_at>=f.paid_at\n          AND NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.order_id=o.id AND h.kind='handover_verified')\n AND ((NEW.deadline_event_id IS NULL AND NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.order_id=o.id AND h.kind='cancel_requested')) OR (NEW.deadline_event_id IS NOT NULL AND NEW.mode='cancel_now' AND EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.id=NEW.deadline_event_id AND h.order_id=o.id AND h.kind='cancel_requested' AND h.occurred_at<=NEW.requested_at)))\n          FOR UPDATE OF o;\n        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation requires owned paid order'; END IF;\n      ELSIF TG_TABLE_NAME='commerce_cancellation_items' THEN\n        SELECT r.order_id INTO oid FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id;\n        PERFORM 1 FROM commerce_checkout_orders WHERE id=oid FOR UPDATE;\n        SELECT quantity-COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded' AND source_kind<>'cancellation'),0) INTO capacity FROM commerce_ledger_items WHERE id=NEW.item_id AND order_id=oid;\n        SELECT COALESCE(SUM(quantity),0) INTO already FROM commerce_cancellation_items WHERE item_id=NEW.item_id AND commerce_cancellation_active(request_id);\n        already=already+COALESCE((SELECT sum(i.quantity) FROM commerce_dispute_items i WHERE i.item_id=NEW.item_id AND NOT EXISTS(SELECT 1 FROM commerce_after_sale_settlements s WHERE s.source_kind='dispute' AND s.source_id=i.case_id AND s.item_id=i.item_id)),0);\n        IF capacity IS NULL OR NEW.quantity+already>capacity THEN RAISE EXCEPTION 'Cancellation quantity exceeds paid item scope'; END IF;\n      ELSE\n        PERFORM 1 FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id AND r.mode='wait_for_seller'\n          AND NEW.occurred_at>=r.requested_at AND (NEW.kind<>'wait_expired' OR NEW.occurred_at>=r.wait_until) AND NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE request_id=r.id);\n        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation decision must follow an undecided original wait'; END IF;\n      END IF;\n      RETURN NEW;\n    END; $$ LANGUAGE plpgsql"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_cancellation_requests WHERE deadline_event_id IS NOT NULL) THEN RAISE EXCEPTION 'Retain deadline cancellation audit links'; END IF; END $$"
    )
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_cancellation_scope() RETURNS trigger AS $$\n    DECLARE oid UUID; capacity NUMERIC; already NUMERIC;\n    BEGIN\n      IF TG_TABLE_NAME='commerce_cancellation_requests' THEN\n        PERFORM 1 FROM commerce_checkout_orders o JOIN commerce_order_fulfilments f ON f.order_id=o.id\n          WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id AND o.status='paid'\n          AND f.state<>'dispatched' AND NEW.requested_at>=f.paid_at\n          AND NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.order_id=o.id AND h.kind IN ('handover_verified','cancel_requested'))\n          FOR UPDATE OF o;\n        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation requires owned paid order'; END IF;\n      ELSIF TG_TABLE_NAME='commerce_cancellation_items' THEN\n        SELECT r.order_id INTO oid FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id;\n        PERFORM 1 FROM commerce_checkout_orders WHERE id=oid FOR UPDATE;\n        SELECT quantity INTO capacity FROM commerce_ledger_items WHERE id=NEW.item_id AND order_id=oid;\n        SELECT COALESCE(SUM(quantity),0) INTO already FROM commerce_cancellation_items WHERE item_id=NEW.item_id AND commerce_cancellation_active(request_id);\n        IF capacity IS NULL OR NEW.quantity+already>capacity THEN RAISE EXCEPTION 'Cancellation quantity exceeds paid item scope'; END IF;\n      ELSE\n        PERFORM 1 FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id AND r.mode='wait_for_seller'\n          AND NEW.occurred_at>=r.requested_at AND (NEW.kind<>'wait_expired' OR NEW.occurred_at>=r.wait_until) AND NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE request_id=r.id);\n        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation decision must follow an undecided original wait'; END IF;\n      END IF;\n      RETURN NEW;\n    END; $$ LANGUAGE plpgsql"
    )
    op.execute("DROP INDEX ix_commerce_cancellation_requests_deadline_event_id")
    op.execute(
        "ALTER TABLE commerce_cancellation_requests DROP COLUMN deadline_event_id"
    )
