"""Private bank confirmation, exact refund coordination and verified stock outcomes."""

from alembic import op
from sqlalchemy import text

revision = "t05b20261029b"
down_revision = "t05a20261029a"
branch_labels = depends_on = None
TABLES = [
    "commerce_return_policies",
    "commerce_refund_banks",
    "commerce_refund_operations",
    "commerce_refund_receipts",
    "commerce_after_sale_settlements",
    "commerce_net_release_bases",
    "commerce_refund_stock_outcomes",
    "commerce_refund_preparation",
    "commerce_refund_supplements",
]


def upgrade():
    op.execute(
        "\nCREATE TABLE commerce_return_policies (\n\tid UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\trevision INTEGER NOT NULL, \n\tclient_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tterms JSONB NOT NULL, \n\tactor_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_return_policy_revision UNIQUE (store_id, revision), \n\tCONSTRAINT uq_return_policy_command UNIQUE (store_id, client_id), \n\tFOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE CASCADE, \n\tFOREIGN KEY(actor_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_return_policies_store_id ON commerce_return_policies (store_id)"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_banks (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tprovider VARCHAR(60) NOT NULL, \n\tciphertext TEXT NOT NULL, \n\tsequence INTEGER NOT NULL, \n\tresolution_attempts INTEGER DEFAULT '0' NOT NULL, \n\tstate VARCHAR(24) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_bank_command UNIQUE (order_id, client_id), \n\tCONSTRAINT uq_refund_bank_sequence UNIQUE (order_id, sequence), \n\tCONSTRAINT ck_refund_bank_state CHECK (state IN ('resolving','resolved','confirmed','unavailable')), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(buyer_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_refund_banks_order_id ON commerce_refund_banks (order_id)"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_operations (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tsource_kind VARCHAR(24) NOT NULL, \n\tsource_id UUID NOT NULL, \n\tprovider VARCHAR(60) NOT NULL, \n\treference VARCHAR(80) NOT NULL, \n\tbank_id UUID NOT NULL, \n\tplan JSONB NOT NULL, \n\tfunding JSONB NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\tfee_minor BIGINT NOT NULL, \n\tstate VARCHAR(24) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tbank_paid_at TIMESTAMP WITH TIME ZONE, \n\tbank_net_minor BIGINT, \n\tsubmitted_at TIMESTAMP WITH TIME ZONE, \n\trecovery_attempts INTEGER DEFAULT '0' NOT NULL, \n\texternal_operation_id VARCHAR(100), \n\tlast_observed_at TIMESTAMP WITH TIME ZONE, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_operation_command UNIQUE (order_id, client_id), \n\tCONSTRAINT uq_refund_reference UNIQUE (provider, reference), \n\tCONSTRAINT ck_refund_operation CHECK (source_kind IN ('dispute','cancellation','revised_price') AND amount_minor>0 AND fee_minor>=0 AND state IN ('prepared','submitting','unknown','pending','succeeded','failed','needs_review','cancelled')), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(buyer_id) REFERENCES users (id), \n\tFOREIGN KEY(bank_id) REFERENCES commerce_refund_banks (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_refund_operations_order_id ON commerce_refund_operations (order_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_active_refund_source ON commerce_refund_operations (source_kind, source_id) WHERE state <> 'cancelled'"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_receipts (\n\tid UUID NOT NULL, \n\toperation_id UUID NOT NULL, \n\tprovider VARCHAR(60) NOT NULL, \n\tevent_id VARCHAR(200) NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\toutcome VARCHAR(24) NOT NULL, \n\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_receipt_event UNIQUE (provider, event_id), \n\tFOREIGN KEY(operation_id) REFERENCES commerce_refund_operations (id) ON DELETE CASCADE\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_refund_receipts_operation_id ON commerce_refund_receipts (operation_id)"
    )
    op.execute(
        "\nCREATE TABLE commerce_after_sale_settlements (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\titem_id UUID NOT NULL, \n\tsource_kind VARCHAR(24) NOT NULL, \n\tsource_id UUID NOT NULL, \n\toperation_id UUID, \n\tquantity NUMERIC(24, 6) NOT NULL, \n\toutcome VARCHAR(24) NOT NULL, \n\tdata JSONB NOT NULL, \n\tsettled_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_after_sale_item UNIQUE (source_kind, source_id, item_id), \n\tCONSTRAINT ck_after_sale_outcome CHECK (quantity>=0 AND outcome IN ('refunded','kept','repriced')), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(item_id) REFERENCES commerce_ledger_items (id) ON DELETE CASCADE, \n\tFOREIGN KEY(operation_id) REFERENCES commerce_refund_operations (id) ON DELETE CASCADE\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_after_sale_settlements_item_id ON commerce_after_sale_settlements (item_id)"
    )
    op.execute(
        "CREATE INDEX ix_commerce_after_sale_settlements_order_id ON commerce_after_sale_settlements (order_id)"
    )
    op.execute(
        "\nCREATE TABLE commerce_net_release_bases (\n\tid UUID NOT NULL, \n\titem_id UUID NOT NULL, \n\tsettlement_id UUID NOT NULL, \n\tsequence INTEGER NOT NULL, \n\tcumulative_quantity NUMERIC(24, 6) NOT NULL, \n\tcumulative_minor BIGINT NOT NULL, \n\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(item_id) REFERENCES commerce_ledger_items (id) ON DELETE CASCADE, \n\tUNIQUE (settlement_id), \n\tFOREIGN KEY(settlement_id) REFERENCES commerce_after_sale_settlements (id) ON DELETE CASCADE\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_net_release_bases_item_id ON commerce_net_release_bases (item_id)"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_stock_outcomes (\n\tid UUID NOT NULL, \n\tsettlement_id UUID NOT NULL, \n\tactor_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tdisposition VARCHAR(16) NOT NULL, \n\tquantity_base NUMERIC(24, 6) NOT NULL, \n\trecorded_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_refund_stock_outcome CHECK (disposition IN ('restock','do_not_restock') AND quantity_base>0), \n\tUNIQUE (settlement_id), \n\tFOREIGN KEY(settlement_id) REFERENCES commerce_after_sale_settlements (id) ON DELETE CASCADE, \n\tFOREIGN KEY(actor_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_preparation (\n\torder_id UUID NOT NULL, \n\tgeneration VARCHAR(64) NOT NULL, \n\tattempts INTEGER NOT NULL, \n\tstate VARCHAR(24) NOT NULL, \n\tPRIMARY KEY (order_id), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id) ON DELETE CASCADE\n)\n\n"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_supplements (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\titem_id UUID NOT NULL, \n\tsource_kind VARCHAR(24) NOT NULL, \n\tsource_id UUID NOT NULL, \n\tprovider VARCHAR(60) NOT NULL, \n\tevent_id VARCHAR(200) NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\trecorded_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_supplement_event UNIQUE (provider, event_id), \n\tCONSTRAINT ck_refund_supplement_amount CHECK (amount_minor>0), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(item_id) REFERENCES commerce_ledger_items (id) ON DELETE CASCADE\n)\n\n"
    )
    op.execute(
        "ALTER TABLE commerce_item_releases ADD COLUMN epoch_id UUID REFERENCES commerce_net_release_bases(id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_refund_external ON commerce_refund_operations(provider,external_operation_id) WHERE external_operation_id IS NOT NULL"
    )
    op.execute("ALTER TABLE commerce_item_disputes DROP CONSTRAINT ck_dispute_reason")
    op.execute(
        "ALTER TABLE commerce_item_disputes ADD CONSTRAINT ck_dispute_reason CHECK(reason IN ('missing','incorrect','damaged','misrepresented','change_of_mind'))"
    )
    for table in [
        "commerce_return_policies",
        "commerce_refund_receipts",
        "commerce_after_sale_settlements",
        "commerce_net_release_bases",
        "commerce_refund_stock_outcomes",
        "commerce_refund_supplements",
    ]:
        op.execute(
            f"CREATE TRIGGER immutable_after_sale BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_refund_bank() RETURNS trigger AS $$ BEGIN
      IF TG_OP='DELETE' THEN IF pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Retain refund bank audit'; END IF; RETURN OLD; END IF;
      IF TG_OP='INSERT' THEN
        IF NOT EXISTS(SELECT 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND buyer_id=NEW.buyer_id) OR NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_refund_banks WHERE order_id=NEW.order_id),0)+1 OR NEW.state<>'resolving' OR NEW.confirmed_at IS NOT NULL OR NEW.expires_at<=NEW.created_at THEN RAISE EXCEPTION 'Refund bank scope mismatch'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['state','ciphertext','confirmed_at','resolution_attempts']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','ciphertext','confirmed_at','resolution_attempts'])
          OR NOT ((OLD.state='resolving' AND NEW.state='resolving' AND NEW.ciphertext=OLD.ciphertext AND NEW.confirmed_at IS NULL AND NEW.resolution_attempts=OLD.resolution_attempts+1 AND NEW.resolution_attempts<=3) OR (OLD.state='resolving' AND NEW.state='resolved' AND NEW.confirmed_at IS NULL AND NEW.resolution_attempts=OLD.resolution_attempts) OR (OLD.state='resolved' AND NEW.state='confirmed' AND NEW.confirmed_at IS NOT NULL AND NEW.ciphertext=OLD.ciphertext)) THEN RAISE EXCEPTION 'Refund beneficiary is immutable after resolution'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_refund_bank BEFORE INSERT OR UPDATE OR DELETE ON commerce_refund_banks FOR EACH ROW EXECUTE FUNCTION guard_refund_bank()"
    )
    op.execute("""CREATE FUNCTION guard_refund_operation() RETURNS trigger AS $$ BEGIN
      IF TG_OP='DELETE' THEN IF pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Retain refund operation'; END IF; RETURN OLD; END IF;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id FOR UPDATE;
      IF TG_OP='INSERT' THEN
        IF NEW.state<>'prepared' OR NEW.submitted_at IS NOT NULL OR NEW.external_operation_id IS NOT NULL
          OR NOT EXISTS(SELECT 1 FROM commerce_refund_banks b JOIN commerce_checkout_orders o ON o.id=b.order_id WHERE b.id=NEW.bank_id AND b.order_id=NEW.order_id AND b.buyer_id=NEW.buyer_id AND o.buyer_id=NEW.buyer_id AND b.provider=NEW.provider AND b.state='confirmed')
          OR NEW.amount_minor<>(NEW.plan->>'amount_minor')::bigint OR NEW.source_kind IS DISTINCT FROM NEW.plan->>'source_kind' OR NEW.source_id::text IS DISTINCT FROM NEW.plan->>'source_id'
          OR NEW.amount_minor+NEW.fee_minor<>(SELECT sum((value->>'amount_minor')::bigint) FROM jsonb_array_elements(NEW.funding)) THEN RAISE EXCEPTION 'Refund scope/funding mismatch'; END IF;
        IF EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.funding) f LEFT JOIN commerce_ledger_items i ON i.id=(f.value->>'item_id')::uuid WHERE i.id IS NULL OR i.order_id<>NEW.order_id OR (f.value->>'amount_minor')::bigint<=0) THEN RAISE EXCEPTION 'Unknown refund funding item'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','recovery_attempts','bank_paid_at','bank_net_minor']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','recovery_attempts','bank_paid_at','bank_net_minor'])
          OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)
          OR (OLD.external_operation_id IS NOT NULL AND NEW.external_operation_id IS DISTINCT FROM OLD.external_operation_id)
          OR (OLD.bank_paid_at IS NOT NULL AND (NEW.bank_paid_at IS DISTINCT FROM OLD.bank_paid_at OR NEW.bank_net_minor IS DISTINCT FROM OLD.bank_net_minor)) OR NEW.recovery_attempts<OLD.recovery_attempts
          OR (OLD.state='prepared' AND NEW.state NOT IN ('prepared','submitting','cancelled','needs_review'))
          OR (OLD.state IN ('submitting','unknown','pending') AND NEW.state NOT IN ('submitting','unknown','pending','succeeded','failed','needs_review'))
          OR (OLD.state IN ('succeeded','failed','cancelled','needs_review') AND NEW.state NOT IN (OLD.state,'needs_review')) THEN RAISE EXCEPTION 'Refund submission fence is immutable'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_refund_operation BEFORE INSERT OR UPDATE OR DELETE ON commerce_refund_operations FOR EACH ROW EXECUTE FUNCTION guard_refund_operation()"
    )
    op.execute("""CREATE FUNCTION guard_after_sale_settlement() RETURNS trigger AS $$ DECLARE item RECORD;oprow RECORD;BEGIN
      SELECT * INTO item FROM commerce_ledger_items WHERE id=NEW.item_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND id=item.order_id FOR UPDATE;
      IF NOT FOUND OR NEW.settled_at<item.created_at OR NEW.quantity>item.quantity THEN RAISE EXCEPTION 'Settlement paid scope mismatch'; END IF;
      IF NEW.operation_id IS NOT NULL THEN
        SELECT * INTO oprow FROM commerce_refund_operations WHERE id=NEW.operation_id;
        IF oprow.order_id<>NEW.order_id OR oprow.source_kind<>NEW.source_kind OR oprow.source_id<>NEW.source_id OR oprow.state NOT IN ('submitting','unknown','pending','succeeded') THEN RAISE EXCEPTION 'Settlement operation mismatch'; END IF;
        IF NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE id=(NEW.data->>'journal_id')::uuid AND kind='refund' AND provenance->>'refund_id'=NEW.operation_id::text) THEN RAISE EXCEPTION 'Verified refund journal required'; END IF;
      ELSIF NEW.outcome<>'kept' AND COALESCE((NEW.data->'line'->>'amount_minor')::bigint,1)<>0 THEN RAISE EXCEPTION 'Paid refund needs a verified operation'; END IF;
      IF NEW.source_kind='dispute' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_items i JOIN commerce_item_disputes c ON c.id=i.case_id WHERE i.case_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND (NEW.outcome='kept' OR NEW.quantity=i.quantity)) THEN RAISE EXCEPTION 'Dispute settlement quantity mismatch'; END IF;
      IF NEW.source_kind='cancellation' AND NOT EXISTS(SELECT 1 FROM commerce_cancellation_items i JOIN commerce_cancellation_requests c ON c.id=i.request_id WHERE i.request_id=NEW.source_id AND i.item_id=NEW.item_id AND c.order_id=NEW.order_id AND NEW.quantity=i.quantity AND commerce_cancellation_active(i.request_id)) THEN RAISE EXCEPTION 'Cancellation settlement quantity mismatch'; END IF;
      IF NEW.source_kind='revised_price' AND (NEW.quantity<>0 OR NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE id=NEW.source_id AND terms->'item_ids' ? NEW.item_id::text)) THEN RAISE EXCEPTION 'Revised-price settlement mismatch'; END IF;
      IF NEW.outcome='refunded' AND NEW.quantity+COALESCE((SELECT sum(quantity) FROM commerce_after_sale_settlements WHERE item_id=NEW.item_id AND outcome='refunded'),0)>item.quantity THEN RAISE EXCEPTION 'Refunded quantity exceeds purchase'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_after_sale_settlement BEFORE INSERT ON commerce_after_sale_settlements FOR EACH ROW EXECUTE FUNCTION guard_after_sale_settlement()"
    )
    op.execute("""CREATE FUNCTION guard_net_release_basis() RETURNS trigger AS $$ BEGIN
      PERFORM 1 FROM commerce_ledger_items WHERE id=NEW.item_id FOR UPDATE;
      IF NOT EXISTS(SELECT 1 FROM commerce_after_sale_settlements WHERE id=NEW.settlement_id AND item_id=NEW.item_id AND settled_at=NEW.observed_at)
        OR NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_net_release_bases WHERE item_id=NEW.item_id),0)+1 OR NEW.cumulative_quantity<0 OR NEW.cumulative_minor<0 OR NEW.cumulative_quantity>(SELECT quantity FROM commerce_ledger_items WHERE id=NEW.item_id) THEN RAISE EXCEPTION 'Verified net release basis required'; END IF;RETURN NEW;END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_net_release_basis BEFORE INSERT ON commerce_net_release_bases FOR EACH ROW EXECUTE FUNCTION guard_net_release_basis()"
    )
    op.execute("""CREATE OR REPLACE FUNCTION guard_item_release_scope() RETURNS trigger AS $$ DECLARE epoch UUID;bm BIGINT=0;bq NUMERIC=0;lastq NUMERIC;lastm BIGINT;bt TIMESTAMPTZ; BEGIN
      PERFORM 1 FROM commerce_ledger_items WHERE id=NEW.item_id FOR UPDATE;
      SELECT id,cumulative_minor,cumulative_quantity,observed_at INTO epoch,bm,bq,bt FROM commerce_net_release_bases WHERE item_id=NEW.item_id ORDER BY sequence DESC LIMIT 1;
      IF NEW.epoch_id IS DISTINCT FROM epoch THEN RAISE EXCEPTION 'Current settlement epoch required'; END IF;
      SELECT max(cumulative_quantity),max(cumulative_minor) INTO lastq,lastm FROM commerce_item_releases WHERE item_id=NEW.item_id AND epoch_id IS NOT DISTINCT FROM epoch;
      IF NOT EXISTS(SELECT 1 FROM commerce_ledger_items i JOIN commerce_payment_attempts a ON a.id=i.attempt_id WHERE i.id=NEW.item_id AND i.order_id=NEW.order_id AND a.provider=NEW.provider AND NEW.cumulative_quantity<=i.quantity AND NEW.cumulative_minor<=i.seller_net_minor)
        OR NEW.amount_minor<>NEW.cumulative_minor-COALESCE(lastm,bm,0)
        OR (lastq IS NOT NULL AND NEW.cumulative_quantity<=lastq)
        OR (lastq IS NULL AND NEW.cumulative_quantity<COALESCE(bq,0))
        OR (NEW.cumulative_quantity=COALESCE(lastq,bq,0) AND NEW.amount_minor<=0)
        OR EXISTS(SELECT 1 FROM commerce_item_releases r WHERE r.item_id=NEW.item_id AND (r.observed_at>NEW.observed_at))
        OR (bt IS NOT NULL AND bt>NEW.observed_at) THEN RAISE EXCEPTION 'Invalid item release epoch or cumulative history'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    # Keep the earlier private scope guard; extend its fixed payer check to the
    # pre-purchase merchant policy for explicitly enabled change-of-mind returns.
    definition = op.get_bind().scalar(
        text("SELECT pg_get_functiondef('guard_return_event()'::regprocedure)")
    )
    definition = definition.replace(
        "NEW.data->>'shipping_payer' IS DISTINCT FROM 'seller_or_responsible_provider'",
        "NEW.data->>'shipping_payer' IS DISTINCT FROM (CASE WHEN (SELECT c.reason='change_of_mind' AND COALESCE((o.snapshot->'return_policy'->'terms'->>'buyer_pays_return')::boolean,false) FROM commerce_item_disputes c JOIN commerce_checkout_orders o ON o.id=c.order_id WHERE c.id=NEW.case_id) THEN 'buyer' ELSE 'seller_or_responsible_provider' END)",
    )
    op.execute(definition)


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_refund_banks) OR EXISTS(SELECT 1 FROM commerce_after_sale_settlements) OR EXISTS(SELECT 1 FROM commerce_return_policies) THEN RAISE EXCEPTION 'Retain private after-sales audit'; END IF; END $$"
    )
    op.execute("ALTER TABLE commerce_item_releases DROP COLUMN epoch_id")
    for table in reversed(TABLES):
        op.drop_table(table)
    for fn in [
        "guard_refund_bank",
        "guard_refund_operation",
        "guard_after_sale_settlement",
        "guard_net_release_basis",
    ]:
        op.execute(f"DROP FUNCTION {fn}()")
    # Restore parent definitions without rewriting their historical source.
    from importlib import import_module

    parent = import_module(
        "api.v1.database.migrations.versions.t03d20261027d_dispatch_item_release"
    )
    # Parent functions are restored by extracting their original CREATE statements.
    import inspect, re

    for module, fn in [
        (parent, "guard_item_release_scope"),
        (
            import_module(
                "api.v1.database.migrations.versions.t05a20261029a_return_arrangements"
            ),
            "guard_return_event",
        ),
    ]:
        src = inspect.getsource(module)
        statement = re.search(
            r"CREATE FUNCTION " + fn + r"\(\).*?LANGUAGE plpgsql", src, re.S
        ).group(0)
        op.execute(
            statement.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
        )
    op.execute("ALTER TABLE commerce_item_disputes DROP CONSTRAINT ck_dispute_reason")
    op.execute(
        "ALTER TABLE commerce_item_disputes ADD CONSTRAINT ck_dispute_reason CHECK(reason IN ('missing','incorrect','damaged','misrepresented'))"
    )
