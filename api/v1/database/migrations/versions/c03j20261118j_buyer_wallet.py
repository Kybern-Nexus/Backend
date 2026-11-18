"""Provider-held buyer wallet and independent bank withdrawals.

Frozen schema, independent of future application model definitions.
"""

from alembic import op

revision = "c03j20261118j"
down_revision = "c03i20261117i"
branch_labels = None
depends_on = None

DDL = [
    "\nCREATE TABLE buyer_wallet_refunds (\n\tid UUID NOT NULL, \n\treference VARCHAR(32) NOT NULL, \n\torder_id UUID NOT NULL, \n\tattempt_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tsource_kind VARCHAR(24) NOT NULL, \n\tsource_id UUID NOT NULL, \n\tsource_version VARCHAR(64) NOT NULL, \n\tplan JSONB NOT NULL, \n\texpected_minor BIGINT NOT NULL, \n\tcredited_minor BIGINT NOT NULL, \n\tstate VARCHAR(24) NOT NULL, \n\tphase VARCHAR(24) NOT NULL, \n\treason VARCHAR(64), \n\tcredential_scope VARCHAR(64) NOT NULL, \n\tcontext_digest VARCHAR(64) NOT NULL, \n\tcredit_page INTEGER NOT NULL, \n\thistory_total INTEGER, \n\tcandidate_reference VARCHAR(100), \n\tclaim_id UUID, \n\tlease_until TIMESTAMP WITH TIME ZONE, \n\tattempts INTEGER NOT NULL, \n\tevent_id UUID, \n\tnext_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_wallet_refund_source UNIQUE (source_kind, source_id), \n\tCONSTRAINT ck_wallet_refund CHECK (expected_minor>0 AND credited_minor>=0 AND credited_minor<=expected_minor AND credit_page BETWEEN 1 AND 100 AND state IN ('queued','reading','submitting','unknown','credited','partial','review') AND phase IN ('inspect','buyer_dispute','seller_response','resolve','credit','confirm_credit')), \n\tUNIQUE (reference), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(attempt_id) REFERENCES payluk_order_bindings (attempt_id) ON DELETE RESTRICT, \n\tFOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(event_id) REFERENCES outbox_events (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_wallet_refunds_buyer_id ON buyer_wallet_refunds (buyer_id)",
    "CREATE INDEX ix_buyer_wallet_refunds_order_id ON buyer_wallet_refunds (order_id)",
    "CREATE INDEX ix_wallet_refund_due ON buyer_wallet_refunds (state, next_at)",
    "\nCREATE TABLE buyer_wallet_credits (\n\tid UUID NOT NULL, \n\trefund_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tbinding_id UUID NOT NULL, \n\tenvironment VARCHAR(8) NOT NULL, \n\tmerchant_id BIGINT NOT NULL, \n\tprovider_id VARCHAR(24) NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\trecord_digest VARCHAR(64) NOT NULL, \n\tencrypted_record TEXT NOT NULL, \n\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tjournal_id UUID, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_wallet_credit_provider UNIQUE (environment, merchant_id, provider_id), \n\tCONSTRAINT ck_wallet_credit_scope CHECK (environment='test' AND merchant_id>0 AND amount_minor>0), \n\tUNIQUE (refund_id), \n\tFOREIGN KEY(refund_id) REFERENCES buyer_wallet_refunds (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(binding_id) REFERENCES payluk_customer_bindings (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(journal_id) REFERENCES commerce_ledger_journals (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_wallet_credits_buyer_id ON buyer_wallet_credits (buyer_id)",
    "\nCREATE TABLE buyer_wallet_banks (\n\tid UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tbinding_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tcredential_scope VARCHAR(64) NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tciphertext TEXT NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_wallet_bank_command UNIQUE (buyer_id, client_id), \n\tCONSTRAINT ck_wallet_bank_state CHECK (state IN ('resolving','resolved','confirmed','review')), \n\tFOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(binding_id) REFERENCES payluk_customer_bindings (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_wallet_banks_buyer_id ON buyer_wallet_banks (buyer_id)",
    "\nCREATE TABLE buyer_wallet_withdrawals (\n\tid UUID NOT NULL, \n\treference VARCHAR(32) NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tbinding_id UUID NOT NULL, \n\tbank_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tcredential_scope VARCHAR(64) NOT NULL, \n\tbank_digest VARCHAR(64) NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\tfee_minor BIGINT, \n\treserved_minor BIGINT NOT NULL, \n\tstate VARCHAR(24) NOT NULL, \n\treason VARCHAR(64), \n\tprovider_id VARCHAR(24), \n\trecord_digest VARCHAR(64), \n\tencrypted_record TEXT, \n\tquote_version VARCHAR(64), \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tconfirmation_id UUID, \n\tsubmitted_at TIMESTAMP WITH TIME ZONE, \n\tpaid_at TIMESTAMP WITH TIME ZONE, \n\tclaim_id UUID, \n\tlease_until TIMESTAMP WITH TIME ZONE, \n\tattempts INTEGER NOT NULL, \n\tevent_id UUID, \n\trecovery_id UUID, \n\tnext_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_wallet_withdrawal_command UNIQUE (buyer_id, client_id), \n\tCONSTRAINT ck_wallet_withdrawal CHECK (amount_minor>=100000 AND reserved_minor>=amount_minor AND (fee_minor IS NULL OR fee_minor>=0) AND state IN ('quoting','quote_unknown','quoted','confirmed','submitting','unknown','pending','succeeded','failed','review','expired')), \n\tCONSTRAINT ck_wallet_withdrawal_consent CHECK (state NOT IN ('confirmed','submitting','unknown','pending','succeeded') OR (confirmed_at IS NOT NULL AND confirmation_id IS NOT NULL AND fee_minor IS NOT NULL AND reserved_minor=amount_minor+fee_minor)), \n\tUNIQUE (reference), \n\tFOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(binding_id) REFERENCES payluk_customer_bindings (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(bank_id) REFERENCES buyer_wallet_banks (id) ON DELETE RESTRICT, \n\tUNIQUE (confirmation_id), \n\tFOREIGN KEY(event_id) REFERENCES outbox_events (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(recovery_id) REFERENCES persisted_deadlines (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_wallet_withdrawals_buyer_id ON buyer_wallet_withdrawals (buyer_id)",
    "CREATE INDEX ix_wallet_withdrawal_due ON buyer_wallet_withdrawals (state, next_at)",
    "\nCREATE TABLE buyer_wallet_observations (\n\tid UUID NOT NULL, \n\twithdrawal_id UUID, \n\trefund_id UUID, \n\tphase VARCHAR(24) NOT NULL, \n\trecord_digest VARCHAR(64) NOT NULL, \n\tencrypted_record TEXT NOT NULL, \n\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_wallet_observation_target CHECK ((withdrawal_id IS NULL) <> (refund_id IS NULL)), \n\tFOREIGN KEY(withdrawal_id) REFERENCES buyer_wallet_withdrawals (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(refund_id) REFERENCES buyer_wallet_refunds (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_buyer_wallet_observations_refund_id ON buyer_wallet_observations (refund_id)",
    "CREATE INDEX ix_buyer_wallet_observations_withdrawal_id ON buyer_wallet_observations (withdrawal_id)",
]


OLD_SETTLEMENT_GUARD = "CREATE OR REPLACE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN\n      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;\n      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;\n      IF NEW.operation_id IS NOT NULL THEN\n        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;\n        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;\n        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;\n      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN RAISE EXCEPTION 'Paid refund needs a verified operation'; END IF;\n      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;\n      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"

WALLET_SETTLEMENT_GUARD = "CREATE OR REPLACE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN\n      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;\n      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;\n      IF NEW.operation_id IS NOT NULL THEN\n        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;\n        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;\n        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;\n      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN\n        IF NOT EXISTS(SELECT 1 FROM buyer_wallet_refunds r JOIN buyer_wallet_credits c ON c.refund_id=r.id\n          JOIN commerce_ledger_journals j ON j.id=c.journal_id JOIN commerce_checkout_orders o ON o.id=r.order_id\n          WHERE r.order_id=NEW.order_id AND r.source_kind=NEW.source_kind AND r.source_id=NEW.source_id\n          AND c.buyer_id=o.buyer_id AND c.amount_minor=r.expected_minor\n          AND j.id=(NEW.data->>'journal_id')::uuid AND j.kind='refund' AND j.sealed\n          AND j.amount_minor=c.amount_minor AND j.provenance->>'wallet_refund_id'=r.id::text\n          AND j.provenance->>'wallet_credit_id'=c.id::text AND r.plan->'items' @> jsonb_build_array(NEW.data->'line'))\n        THEN RAISE EXCEPTION 'Paid refund needs verified bank or wallet evidence'; END IF; END IF;\n      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;\n      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;\n      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"


def upgrade():
    for statement in DDL:
        op.execute(statement)
    op.execute(WALLET_SETTLEMENT_GUARD)
    op.execute("""CREATE FUNCTION guard_buyer_wallet_observation() RETURNS trigger AS $$ BEGIN
      RAISE EXCEPTION 'Wallet provider observations are immutable'; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER buyer_wallet_observation_fence BEFORE UPDATE ON buyer_wallet_observations FOR EACH ROW EXECUTE FUNCTION guard_buyer_wallet_observation()"
    )
    op.execute("""CREATE FUNCTION guard_buyer_wallet_withdrawal() RETURNS trigger AS $$ BEGIN
      IF ROW(NEW.id,NEW.reference,NEW.buyer_id,NEW.binding_id,NEW.bank_id,NEW.client_id,NEW.credential_scope,NEW.bank_digest,NEW.amount_minor,NEW.expires_at,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.reference,OLD.buyer_id,OLD.binding_id,OLD.bank_id,OLD.client_id,OLD.credential_scope,OLD.bank_digest,OLD.amount_minor,OLD.expires_at,OLD.created_at)
        OR (OLD.provider_id IS NOT NULL AND ROW(NEW.provider_id,NEW.fee_minor,NEW.reserved_minor,NEW.quote_version)
          IS DISTINCT FROM ROW(OLD.provider_id,OLD.fee_minor,OLD.reserved_minor,OLD.quote_version))
        OR (OLD.confirmed_at IS NOT NULL AND ROW(NEW.confirmed_at,NEW.confirmation_id) IS DISTINCT FROM ROW(OLD.confirmed_at,OLD.confirmation_id))
        OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)
        OR (OLD.paid_at IS NOT NULL AND NEW.paid_at IS DISTINCT FROM OLD.paid_at)
        OR (OLD.state IN ('failed','expired','review') AND NEW.state<>OLD.state)
        OR (OLD.state='succeeded' AND NEW.state NOT IN ('succeeded','review'))
      THEN RAISE EXCEPTION 'Buyer wallet withdrawal fence is immutable'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER buyer_wallet_withdrawal_fence BEFORE UPDATE ON buyer_wallet_withdrawals FOR EACH ROW EXECUTE FUNCTION guard_buyer_wallet_withdrawal()"
    )
    op.execute("""CREATE FUNCTION guard_buyer_wallet_credit() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'journal_id') IS DISTINCT FROM (to_jsonb(OLD)-'journal_id')
        OR (OLD.journal_id IS NOT NULL AND NEW.journal_id IS DISTINCT FROM OLD.journal_id)
      THEN RAISE EXCEPTION 'Verified wallet credit is immutable'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER buyer_wallet_credit_fence BEFORE UPDATE ON buyer_wallet_credits FOR EACH ROW EXECUTE FUNCTION guard_buyer_wallet_credit()"
    )
    op.execute("""CREATE FUNCTION guard_buyer_wallet_refund() RETURNS trigger AS $$ BEGIN
      IF ROW(NEW.id,NEW.reference,NEW.order_id,NEW.attempt_id,NEW.buyer_id,NEW.source_kind,NEW.source_id,NEW.source_version,NEW.plan,NEW.expected_minor,NEW.credential_scope,NEW.context_digest,NEW.created_at)
       IS DISTINCT FROM ROW(OLD.id,OLD.reference,OLD.order_id,OLD.attempt_id,OLD.buyer_id,OLD.source_kind,OLD.source_id,OLD.source_version,OLD.plan,OLD.expected_minor,OLD.credential_scope,OLD.context_digest,OLD.created_at)
       OR NEW.credited_minor<OLD.credited_minor
      THEN RAISE EXCEPTION 'Buyer wallet refund source is immutable'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER buyer_wallet_refund_fence BEFORE UPDATE ON buyer_wallet_refunds FOR EACH ROW EXECUTE FUNCTION guard_buyer_wallet_refund()"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM buyer_wallet_refunds)
      OR EXISTS(SELECT 1 FROM buyer_wallet_withdrawals) OR EXISTS(SELECT 1 FROM buyer_wallet_banks)
      THEN RAISE EXCEPTION 'Retained buyer wallet records prevent downgrade'; END IF; END $$""")
    op.execute(OLD_SETTLEMENT_GUARD)
    for name in (
        "buyer_wallet_observations",
        "buyer_wallet_withdrawals",
        "buyer_wallet_banks",
        "buyer_wallet_credits",
        "buyer_wallet_refunds",
    ):
        op.drop_table(name)
    for name in (
        "guard_buyer_wallet_observation",
        "guard_buyer_wallet_withdrawal",
        "guard_buyer_wallet_credit",
        "guard_buyer_wallet_refund",
    ):
        op.execute("DROP FUNCTION " + name + "()")
