"""Seller-funded refund cash: original-party consent, receipts and credit exclusion."""

from alembic import op

revision = "c02b20261126b"
down_revision = "c02a20261126a"
branch_labels = None
depends_on = None

DDL = [
    "\nCREATE TABLE buyer_refund_funding (\n\tid UUID NOT NULL, \n\treference VARCHAR(40) NOT NULL, \n\trefund_id UUID NOT NULL, \n\tseller_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tcredential_scope VARCHAR(64) NOT NULL, \n\tsource_version VARCHAR(64) NOT NULL, \n\tseller_customer_id VARCHAR(24) NOT NULL, \n\tbuyer_customer_id VARCHAR(24) NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\tfee_minor BIGINT, \n\tstate VARCHAR(24) NOT NULL, \n\tphase VARCHAR(24) NOT NULL, \n\treason VARCHAR(64), \n\tcontext TEXT, \n\tquote_version VARCHAR(64), \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tsubmitted_at TIMESTAMP WITH TIME ZONE, \n\tcredited_at TIMESTAMP WITH TIME ZONE, \n\treconciliation_required_at TIMESTAMP WITH TIME ZONE, \n\tsender_operation_id VARCHAR(24), \n\tbuyer_operation_id VARCHAR(24), \n\tallocations JSONB NOT NULL, \n\tsender_record TEXT, \n\tbuyer_record TEXT, \n\tjournal_id UUID, \n\tclaim_id UUID, \n\tlease_until TIMESTAMP WITH TIME ZONE, \n\tattempts INTEGER NOT NULL, \n\tnext_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_funding_command UNIQUE (seller_id, client_id), \n\tCONSTRAINT uq_refund_funding_sender UNIQUE (credential_scope, sender_operation_id), \n\tCONSTRAINT uq_refund_funding_buyer UNIQUE (credential_scope, buyer_operation_id), \n\tCONSTRAINT ck_refund_funding_amount CHECK (amount_minor>0 AND amount_minor<=9007199254740991 AND (fee_minor IS NULL OR (fee_minor>=0 AND amount_minor::numeric+fee_minor<=9007199254740991)) AND seller_id<>buyer_id AND seller_customer_id<>buyer_customer_id), \n\tCONSTRAINT ck_refund_funding_state CHECK (state IN ('queued','quote_unknown','quoted','confirmed','submitting','unknown','credited','failed','expired','review') AND phase IN ('recipient','phone','quote','quote_read','recheck','recheck_phone','intent','execute','sender','buyer')), \n\tCONSTRAINT ck_refund_funding_consent CHECK (state NOT IN ('confirmed','submitting','unknown','credited') OR (confirmed_at IS NOT NULL AND quote_version IS NOT NULL AND fee_minor IS NOT NULL AND jsonb_array_length(allocations)>0)), \n\tCONSTRAINT ck_refund_funding_credit CHECK (state<>'credited' OR (submitted_at IS NOT NULL AND credited_at IS NOT NULL AND sender_record IS NOT NULL AND buyer_record IS NOT NULL AND sender_operation_id IS NOT NULL AND buyer_operation_id IS NOT NULL AND journal_id IS NOT NULL)), \n\tUNIQUE (reference), \n\tFOREIGN KEY(refund_id) REFERENCES buyer_wallet_refunds (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(seller_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(journal_id) REFERENCES commerce_ledger_journals (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_refund_funding_refund_id ON buyer_refund_funding (refund_id)",
    "CREATE INDEX ix_refund_funding_due ON buyer_refund_funding (state, next_at)",
    "CREATE UNIQUE INDEX uq_refund_funding_active ON buyer_refund_funding (refund_id) WHERE state NOT IN ('failed','expired')",
    "\nCREATE TABLE buyer_refund_funding_observations (\n\tid UUID NOT NULL, \n\tfunding_id UUID NOT NULL, \n\tphase VARCHAR(24) NOT NULL, \n\tdigest VARCHAR(64) NOT NULL, \n\tciphertext TEXT NOT NULL, \n\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(funding_id) REFERENCES buyer_refund_funding (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_refund_funding_observations_funding_id ON buyer_refund_funding_observations (funding_id)",
]
OLD_SETTLEMENT = "CREATE OR REPLACE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN\n      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;\n      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;\n      IF NEW.operation_id IS NOT NULL THEN\n        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;\n        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;\n        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;\n      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN\n        IF NOT EXISTS(SELECT 1 FROM buyer_wallet_refunds r JOIN buyer_wallet_credits c ON c.refund_id=r.id\n          JOIN commerce_ledger_journals j ON j.id=c.journal_id JOIN commerce_checkout_orders o ON o.id=r.order_id\n          WHERE r.order_id=NEW.order_id AND r.source_kind=NEW.source_kind AND r.source_id=NEW.source_id\n          AND c.buyer_id=o.buyer_id AND (c.amount_minor=r.expected_minor OR EXISTS(SELECT 1 FROM commerce_store_credits g WHERE g.id=(NEW.data->>'store_credit_grant_id')::uuid AND g.refund_id=r.id AND g.buyer_id=o.buyer_id AND g.store_id=o.store_id AND g.amount_minor+c.amount_minor=r.expected_minor AND r.state='partial' AND r.reason='original_escrow_fee_pending'))\n          AND j.id=(NEW.data->>'journal_id')::uuid AND j.kind='refund' AND j.sealed\n          AND j.amount_minor=c.amount_minor AND j.provenance->>'wallet_refund_id'=r.id::text\n          AND j.provenance->>'wallet_credit_id'=c.id::text AND r.plan->'items' @> jsonb_build_array(NEW.data->'line'))\n        THEN RAISE EXCEPTION 'Paid refund needs verified bank or wallet evidence'; END IF; END IF;\n      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;\n      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"
NEW_SETTLEMENT = "CREATE OR REPLACE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN\n      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;\n      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;\n      IF NEW.operation_id IS NOT NULL THEN\n        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;\n        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;\n        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;\n      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN\n        IF NOT EXISTS(SELECT 1 FROM buyer_wallet_refunds r JOIN buyer_wallet_credits c ON c.refund_id=r.id\n          JOIN commerce_ledger_journals j ON j.id=c.journal_id JOIN commerce_checkout_orders o ON o.id=r.order_id\n          WHERE r.order_id=NEW.order_id AND r.source_kind=NEW.source_kind AND r.source_id=NEW.source_id\n          AND c.buyer_id=o.buyer_id AND (c.amount_minor=r.expected_minor OR EXISTS(SELECT 1 FROM buyer_refund_funding f JOIN commerce_ledger_journals fj ON fj.id=f.journal_id WHERE f.id=(NEW.data->>'wallet_funding_id')::uuid AND f.refund_id=r.id AND f.buyer_id=o.buyer_id AND f.store_id=o.store_id AND f.state='credited' AND f.amount_minor+c.amount_minor=r.expected_minor AND fj.kind='refund' AND fj.sealed AND fj.amount_minor=f.amount_minor AND fj.provenance->>'refund_funding_id'=f.id::text AND fj.provenance->>'wallet_refund_id'=r.id::text) OR EXISTS(SELECT 1 FROM commerce_store_credits g WHERE g.id=(NEW.data->>'store_credit_grant_id')::uuid AND g.refund_id=r.id AND g.buyer_id=o.buyer_id AND g.store_id=o.store_id AND g.amount_minor+c.amount_minor=r.expected_minor AND r.state='partial' AND r.reason='original_escrow_fee_pending'))\n          AND j.id=(NEW.data->>'journal_id')::uuid AND j.kind='refund' AND j.sealed\n          AND j.amount_minor=c.amount_minor AND j.provenance->>'wallet_refund_id'=r.id::text\n          AND j.provenance->>'wallet_credit_id'=c.id::text AND r.plan->'items' @> jsonb_build_array(NEW.data->'line'))\n        THEN RAISE EXCEPTION 'Paid refund needs verified bank or wallet evidence'; END IF; END IF;\n      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;\n      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"


def upgrade():
    for statement in DDL:
        op.execute(statement)
    op.execute(NEW_SETTLEMENT)
    op.execute("""CREATE FUNCTION refund_funding_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE r RECORD; o RECORD; b RECORD; seller RECORD; buyer RECORD;
    BEGIN
      SELECT * INTO r FROM buyer_wallet_refunds WHERE id=NEW.refund_id;
      SELECT * INTO o FROM commerce_checkout_orders WHERE id=r.order_id FOR UPDATE;
      PERFORM pg_advisory_xact_lock(hashtextextended('store-credit:'||r.buyer_id::text,0));
      SELECT * INTO b FROM payluk_order_bindings WHERE attempt_id=r.attempt_id;
      SELECT * INTO seller FROM payluk_customer_bindings WHERE id=b.seller_binding_id;
      SELECT * INTO buyer FROM payluk_customer_bindings WHERE id=b.buyer_binding_id;
      IF r.id IS NULL OR r.state<>'partial' OR r.reason<>'original_escrow_fee_pending'
         OR NEW.state<>'queued' OR NEW.phase<>'recipient' OR NEW.confirmed_at IS NOT NULL OR NEW.submitted_at IS NOT NULL
         OR NEW.amount_minor<>r.expected_minor-r.credited_minor OR NEW.source_version<>r.source_version
         OR NEW.store_id<>o.store_id OR NEW.buyer_id<>r.buyer_id OR NEW.buyer_id<>buyer.user_id
         OR NEW.seller_id<>seller.user_id OR NEW.buyer_customer_id<>buyer.customer_id OR NEW.seller_customer_id<>seller.customer_id
         OR NEW.credential_scope<>b.credential_scope OR NEW.credential_scope<>r.credential_scope
         OR EXISTS(SELECT 1 FROM commerce_store_credits WHERE refund_id=r.id)
         OR NOT EXISTS(SELECT 1 FROM buyer_wallet_credits c JOIN commerce_ledger_journals j ON j.id=c.journal_id WHERE c.refund_id=r.id AND c.amount_minor=r.credited_minor AND c.buyer_id=r.buyer_id AND j.kind='refund' AND j.sealed AND j.amount_minor=c.amount_minor)
      THEN RAISE EXCEPTION 'Refund funding requires the original approved cash shortfall'; END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER refund_funding_insert BEFORE INSERT ON buyer_refund_funding FOR EACH ROW EXECUTE FUNCTION refund_funding_insert()"
    )
    op.execute("""CREATE FUNCTION refund_credit_exclusion() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE r RECORD;
    BEGIN
      IF NEW.refund_id IS NOT NULL THEN
        SELECT * INTO r FROM buyer_wallet_refunds WHERE id=NEW.refund_id;
        PERFORM 1 FROM commerce_checkout_orders WHERE id=r.order_id FOR UPDATE;
        PERFORM pg_advisory_xact_lock(hashtextextended('store-credit:'||NEW.buyer_id::text,0));
        IF EXISTS(SELECT 1 FROM buyer_refund_funding f WHERE f.refund_id=NEW.refund_id AND f.state NOT IN ('failed','expired') AND (f.confirmed_at IS NOT NULL OR f.expires_at>clock_timestamp() OR f.lease_until>clock_timestamp()))
        THEN RAISE EXCEPTION 'Cash funding excludes duplicate store credit'; END IF;
      END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER refund_credit_exclusion BEFORE INSERT ON commerce_store_credits FOR EACH ROW EXECUTE FUNCTION refund_credit_exclusion()"
    )
    op.execute("""CREATE FUNCTION refund_funding_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.reference,NEW.refund_id,NEW.seller_id,NEW.buyer_id,NEW.store_id,NEW.client_id,NEW.credential_scope,NEW.source_version,NEW.seller_customer_id,NEW.buyer_customer_id,NEW.amount_minor,NEW.expires_at,NEW.created_at)
          IS DISTINCT FROM ROW(OLD.id,OLD.reference,OLD.refund_id,OLD.seller_id,OLD.buyer_id,OLD.store_id,OLD.client_id,OLD.credential_scope,OLD.source_version,OLD.seller_customer_id,OLD.buyer_customer_id,OLD.amount_minor,OLD.expires_at,OLD.created_at)
        OR (OLD.quote_version IS NOT NULL AND ROW(NEW.quote_version,NEW.fee_minor,NEW.context,NEW.sender_operation_id) IS DISTINCT FROM ROW(OLD.quote_version,OLD.fee_minor,OLD.context,OLD.sender_operation_id))
        OR (OLD.confirmed_at IS NOT NULL AND ROW(NEW.confirmed_at,NEW.allocations) IS DISTINCT FROM ROW(OLD.confirmed_at,OLD.allocations))
        OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)
        OR (OLD.sender_record IS NOT NULL AND NEW.sender_record IS DISTINCT FROM OLD.sender_record)
        OR (OLD.buyer_record IS NOT NULL AND ROW(NEW.buyer_record,NEW.buyer_operation_id) IS DISTINCT FROM ROW(OLD.buyer_record,OLD.buyer_operation_id))
        OR (OLD.state IN ('credited','failed','expired','review') AND NEW.state<>OLD.state)
        OR (OLD.reconciliation_required_at IS NOT NULL AND NEW.reconciliation_required_at IS DISTINCT FROM OLD.reconciliation_required_at)
        OR (NEW.reconciliation_required_at IS NOT NULL AND NEW.state<>'credited')
        OR (OLD.credited_at IS NOT NULL AND ROW(NEW.credited_at,NEW.journal_id) IS DISTINCT FROM ROW(OLD.credited_at,OLD.journal_id))
      THEN RAISE EXCEPTION 'Refund funding consent and evidence are immutable'; END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER refund_funding_guard BEFORE UPDATE ON buyer_refund_funding FOR EACH ROW EXECUTE FUNCTION refund_funding_guard()"
    )
    op.execute(
        "CREATE TRIGGER refund_funding_observation_guard BEFORE UPDATE ON buyer_refund_funding_observations FOR EACH ROW EXECUTE FUNCTION store_credit_immutable()"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM buyer_refund_funding) THEN
      RAISE EXCEPTION 'Refund funding history prevents destructive downgrade'; END IF; END $$""")
    op.execute(OLD_SETTLEMENT)
    op.execute("DROP TRIGGER refund_credit_exclusion ON commerce_store_credits")
    op.execute("DROP FUNCTION refund_credit_exclusion()")
    op.drop_table("buyer_refund_funding_observations")
    op.drop_table("buyer_refund_funding")
    op.execute("DROP FUNCTION refund_funding_guard()")
    op.execute("DROP FUNCTION refund_funding_insert()")
