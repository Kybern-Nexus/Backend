"""Non-cash same-store debt grants, payment reservations and immutable audit."""

from alembic import op

revision = "c03m20261118m"
down_revision = "c03l20261118l"
branch_labels = None
depends_on = None
DDL = [
    "\nCREATE TABLE commerce_store_credits (\n\tid UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tseller_id UUID NOT NULL, \n\trefund_id UUID, \n\tsettlement_id UUID, \n\tamount_minor BIGINT NOT NULL, \n\tpolicy VARCHAR(60) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_store_credit_origin CHECK (amount_minor>0 AND amount_minor<=9007199254740991 AND ((refund_id IS NOT NULL)::int+(settlement_id IS NOT NULL)::int)=1), \n\tFOREIGN KEY(buyer_id) REFERENCES users (id), \n\tFOREIGN KEY(store_id) REFERENCES stores (id), \n\tFOREIGN KEY(seller_id) REFERENCES users (id), \n\tUNIQUE (refund_id), \n\tFOREIGN KEY(refund_id) REFERENCES buyer_wallet_refunds (id), \n\tUNIQUE (settlement_id), \n\tFOREIGN KEY(settlement_id) REFERENCES commerce_after_sale_settlements (id)\n)\n\n",
    "\nCREATE TABLE commerce_store_credit_uses (\n\torder_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\tallocations JSONB NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tconsumed_at TIMESTAMP WITH TIME ZONE, \n\tPRIMARY KEY (order_id), \n\tCONSTRAINT ck_store_credit_use CHECK (amount_minor>0 AND amount_minor<=9007199254740991 AND state IN ('reserved','released','consumed')), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id), \n\tFOREIGN KEY(buyer_id) REFERENCES users (id), \n\tFOREIGN KEY(store_id) REFERENCES stores (id)\n)\n\n",
    "\nCREATE TABLE commerce_store_credit_events (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tkind VARCHAR(16) NOT NULL, \n\tsequence BIGINT NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_store_credit_event_sequence UNIQUE (order_id, sequence), \n\tFOREIGN KEY(order_id) REFERENCES commerce_store_credit_uses (order_id)\n)\n\n",
    "CREATE INDEX ix_commerce_store_credits_buyer_id ON commerce_store_credits (buyer_id)",
    "CREATE INDEX ix_commerce_store_credits_store_id ON commerce_store_credits (store_id)",
    "CREATE INDEX ix_commerce_store_credit_uses_buyer_id ON commerce_store_credit_uses (buyer_id)",
]
OLD_GUARD = "CREATE OR REPLACE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN\n      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;\n      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;\n      IF NEW.operation_id IS NOT NULL THEN\n        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;\n        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;\n        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;\n      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN\n        IF NOT EXISTS(SELECT 1 FROM buyer_wallet_refunds r JOIN buyer_wallet_credits c ON c.refund_id=r.id\n          JOIN commerce_ledger_journals j ON j.id=c.journal_id JOIN commerce_checkout_orders o ON o.id=r.order_id\n          WHERE r.order_id=NEW.order_id AND r.source_kind=NEW.source_kind AND r.source_id=NEW.source_id\n          AND c.buyer_id=o.buyer_id AND c.amount_minor=r.expected_minor\n          AND j.id=(NEW.data->>'journal_id')::uuid AND j.kind='refund' AND j.sealed\n          AND j.amount_minor=c.amount_minor AND j.provenance->>'wallet_refund_id'=r.id::text\n          AND j.provenance->>'wallet_credit_id'=c.id::text AND r.plan->'items' @> jsonb_build_array(NEW.data->'line'))\n        THEN RAISE EXCEPTION 'Paid refund needs verified bank or wallet evidence'; END IF; END IF;\n      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;\n      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"
NEW_GUARD = "CREATE OR REPLACE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN\n      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;\n      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;\n      IF NEW.operation_id IS NOT NULL THEN\n        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;\n        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;\n        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;\n      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN\n        IF NOT EXISTS(SELECT 1 FROM buyer_wallet_refunds r JOIN buyer_wallet_credits c ON c.refund_id=r.id\n          JOIN commerce_ledger_journals j ON j.id=c.journal_id JOIN commerce_checkout_orders o ON o.id=r.order_id\n          WHERE r.order_id=NEW.order_id AND r.source_kind=NEW.source_kind AND r.source_id=NEW.source_id\n          AND c.buyer_id=o.buyer_id AND (c.amount_minor=r.expected_minor OR EXISTS(SELECT 1 FROM commerce_store_credits g WHERE g.id=(NEW.data->>'store_credit_grant_id')::uuid AND g.refund_id=r.id AND g.buyer_id=o.buyer_id AND g.store_id=o.store_id AND g.amount_minor+c.amount_minor=r.expected_minor AND r.state='partial' AND r.reason='original_escrow_fee_pending'))\n          AND j.id=(NEW.data->>'journal_id')::uuid AND j.kind='refund' AND j.sealed\n          AND j.amount_minor=c.amount_minor AND j.provenance->>'wallet_refund_id'=r.id::text\n          AND j.provenance->>'wallet_credit_id'=c.id::text AND r.plan->'items' @> jsonb_build_array(NEW.data->'line'))\n        THEN RAISE EXCEPTION 'Paid refund needs verified bank or wallet evidence'; END IF; END IF;\n      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;\n      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"


def upgrade():
    for sql in DDL:
        op.execute(sql)
    op.execute(NEW_GUARD)
    op.execute(
        "CREATE FUNCTION store_credit_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Store credit evidence is immutable'; END $$"
    )
    for table in ("commerce_store_credits", "commerce_store_credit_events"):
        op.execute(
            f"CREATE TRIGGER store_credit_immutable BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION store_credit_immutable()"
        )
    op.execute("""CREATE FUNCTION store_credit_use_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
    IF ROW(NEW.order_id,NEW.buyer_id,NEW.store_id,NEW.amount_minor,NEW.created_at) IS DISTINCT FROM ROW(OLD.order_id,OLD.buyer_id,OLD.store_id,OLD.amount_minor,OLD.created_at)
    OR (OLD.state='consumed' AND ROW(NEW.state,NEW.allocations,NEW.consumed_at) IS DISTINCT FROM ROW(OLD.state,OLD.allocations,OLD.consumed_at))
    OR (OLD.state='reserved' AND NEW.allocations IS DISTINCT FROM OLD.allocations)
    THEN RAISE EXCEPTION 'Store credit payment evidence is immutable'; END IF; RETURN NEW; END $$""")
    op.execute(
        "CREATE TRIGGER store_credit_use_guard BEFORE UPDATE ON commerce_store_credit_uses FOR EACH ROW EXECUTE FUNCTION store_credit_use_guard()"
    )

    op.execute("""CREATE FUNCTION store_credit_conservation() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE pair RECORD; g RECORD; used BIGINT; total BIGINT:=0; o RECORD;
    BEGIN
      PERFORM pg_advisory_xact_lock(hashtextextended('store-credit:'||NEW.buyer_id::text,0));
      SELECT * INTO o FROM commerce_checkout_orders WHERE id=NEW.order_id;
      IF o.buyer_id<>NEW.buyer_id OR o.store_id<>NEW.store_id OR (o.snapshot->'store_credit'->>'amount_minor')::bigint IS DISTINCT FROM NEW.amount_minor OR jsonb_typeof(NEW.allocations)<>'object' THEN RAISE EXCEPTION 'Credit order mismatch'; END IF;
      FOR pair IN SELECT * FROM jsonb_each_text(NEW.allocations) LOOP
        IF pair.value !~ '^[1-9][0-9]{0,15}$' THEN RAISE EXCEPTION 'Exact positive credit shares required'; END IF;
        SELECT * INTO g FROM commerce_store_credits WHERE id=pair.key::uuid;
        IF NOT FOUND OR g.buyer_id<>NEW.buyer_id OR g.store_id<>NEW.store_id THEN RAISE EXCEPTION 'Credit owner mismatch'; END IF;
        total:=total+pair.value::bigint;
        IF NEW.state IN ('reserved','consumed') THEN
          SELECT COALESCE(sum((u.allocations->>pair.key)::bigint),0) INTO used FROM commerce_store_credit_uses u WHERE u.order_id<>NEW.order_id AND u.state IN ('reserved','consumed') AND u.allocations ? pair.key;
          IF used+pair.value::bigint>g.amount_minor THEN RAISE EXCEPTION 'Credit already reserved or used'; END IF;
        END IF;
      END LOOP;
      IF total<>NEW.amount_minor THEN RAISE EXCEPTION 'Credit allocation mismatch'; END IF;
      IF TG_OP='UPDATE' AND OLD.state='released' AND NEW.state='consumed' THEN RAISE EXCEPTION 'Released credit cannot be consumed'; END IF;
      IF NEW.state='consumed' AND (NEW.consumed_at IS NULL OR o.status<>'paid' OR NOT EXISTS(SELECT 1 FROM commerce_payment_attempts a WHERE a.order_id=NEW.order_id AND a.state='confirmed')) THEN RAISE EXCEPTION 'Confirmed payment required for credit use'; END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER store_credit_conservation BEFORE INSERT OR UPDATE ON commerce_store_credit_uses FOR EACH ROW EXECUTE FUNCTION store_credit_conservation()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_store_credits) OR EXISTS(SELECT 1 FROM commerce_store_credit_uses) THEN RAISE EXCEPTION 'Store credit requires explicit archival before downgrade'; END IF; END $$"
    )
    op.execute(OLD_GUARD)
    for table in (
        "commerce_store_credit_events",
        "commerce_store_credit_uses",
        "commerce_store_credits",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION store_credit_conservation()")
    op.execute("DROP FUNCTION store_credit_use_guard()")
    op.execute("DROP FUNCTION store_credit_immutable()")
