"""Immutable verified refund reviews and transaction-complete bank settlement."""

from alembic import op

revision = "t05e20261029e"
down_revision = "t05d20261029d"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE commerce_refund_operations ADD COLUMN review_generation INTEGER NOT NULL DEFAULT 0 CHECK(review_generation>=0 AND review_generation<=3)"
    )
    op.execute(
        "\nCREATE TABLE commerce_refund_reviews (\n\tid UUID NOT NULL, \n\toperation_id UUID NOT NULL, \n\tprovider VARCHAR(60) NOT NULL, \n\tevent_id VARCHAR(200) NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tgeneration INTEGER NOT NULL, \n\tfrom_state VARCHAR(24) NOT NULL, \n\taction VARCHAR(24) NOT NULL, \n\tevidence JSONB NOT NULL, \n\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_review_event UNIQUE (provider, event_id), \n\tCONSTRAINT uq_refund_review_generation UNIQUE (operation_id, generation), \n\tCONSTRAINT ck_refund_review_action CHECK (generation>0 AND action IN ('resume_lookup','confirm_paid','close_unpaid')), \n\tFOREIGN KEY(operation_id) REFERENCES commerce_refund_operations (id) ON DELETE CASCADE\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_commerce_refund_reviews_operation_id ON commerce_refund_reviews (operation_id)"
    )
    op.execute(
        "CREATE FUNCTION guard_refund_review() RETURNS trigger AS $$ DECLARE r RECORD; BEGIN\n SELECT * INTO r FROM commerce_refund_operations WHERE id=NEW.operation_id;\n PERFORM 1 FROM commerce_checkout_orders WHERE id=r.order_id FOR UPDATE;\n IF NOT FOUND OR NEW.provider<>r.provider OR NEW.from_state<>r.state OR NEW.generation<>r.review_generation+1 OR NEW.generation>3 OR r.submitted_at IS NULL OR NEW.observed_at<r.submitted_at OR NEW.evidence->>'reference' IS DISTINCT FROM r.reference OR (NEW.evidence->>'amount_minor')::bigint IS DISTINCT FROM r.amount_minor OR (NEW.action='close_unpaid' AND (r.bank_paid_at IS NOT NULL OR NEW.evidence->>'no_credit_final' IS DISTINCT FROM 'true')) THEN RAISE EXCEPTION 'Refund review must bind original submitted operation'; END IF;\n RETURN NEW; END; $$ LANGUAGE plpgsql"
    )
    op.execute(
        "CREATE TRIGGER scoped_refund_review BEFORE INSERT ON commerce_refund_reviews FOR EACH ROW EXECUTE FUNCTION guard_refund_review()"
    )
    op.execute(
        "CREATE TRIGGER immutable_refund_review BEFORE UPDATE OR DELETE ON commerce_refund_reviews FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_refund_operation() RETURNS trigger AS $$ DECLARE reviewed BOOLEAN=FALSE; BEGIN\n      IF TG_OP='DELETE' THEN IF pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Retain refund operation'; END IF; RETURN OLD; END IF;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id FOR UPDATE;\n      IF TG_OP='INSERT' THEN\n        IF NEW.state<>'prepared' OR NEW.submitted_at IS NOT NULL OR NEW.external_operation_id IS NOT NULL\n          OR NOT EXISTS(SELECT 1 FROM commerce_refund_banks b JOIN commerce_checkout_orders o ON o.id=b.order_id WHERE b.id=NEW.bank_id AND b.order_id=NEW.order_id AND b.buyer_id=NEW.buyer_id AND o.buyer_id=NEW.buyer_id AND b.provider=NEW.provider AND b.state='confirmed')\n          OR NEW.amount_minor<>(NEW.plan->>'amount_minor')::bigint OR NEW.source_kind IS DISTINCT FROM NEW.plan->>'source_kind' OR NEW.source_id::text IS DISTINCT FROM NEW.plan->>'source_id'\n          OR NEW.amount_minor+NEW.fee_minor<>(SELECT sum((value->>'amount_minor')::bigint) FROM jsonb_array_elements(NEW.funding)) THEN RAISE EXCEPTION 'Refund scope/funding mismatch'; END IF;\n        IF EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.funding) f LEFT JOIN commerce_ledger_items i ON i.id=(f.value->>'item_id')::uuid WHERE i.id IS NULL OR i.order_id<>NEW.order_id OR (f.value->>'amount_minor')::bigint<=0) THEN RAISE EXCEPTION 'Unknown refund funding item'; END IF;\n      ELSE\n        IF NEW.review_generation<>OLD.review_generation THEN\n IF NEW.review_generation<>OLD.review_generation+1 OR NOT EXISTS(SELECT 1 FROM commerce_refund_reviews r WHERE r.operation_id=NEW.id AND r.generation=NEW.review_generation AND r.from_state=OLD.state AND NEW.state=CASE WHEN r.action='close_unpaid' THEN 'cancelled' WHEN OLD.bank_paid_at IS NOT NULL AND r.action='confirm_paid' THEN 'succeeded' ELSE 'unknown' END) THEN RAISE EXCEPTION 'Verified refund review required'; END IF;\n reviewed=TRUE;\n END IF;\n IF (to_jsonb(NEW)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','recovery_attempts','review_generation','bank_paid_at','bank_net_minor']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','recovery_attempts','review_generation','bank_paid_at','bank_net_minor'])\n          OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)\n          OR (OLD.external_operation_id IS NOT NULL AND NEW.external_operation_id IS DISTINCT FROM OLD.external_operation_id)\n          OR (OLD.bank_paid_at IS NOT NULL AND (NEW.bank_paid_at IS DISTINCT FROM OLD.bank_paid_at OR NEW.bank_net_minor IS DISTINCT FROM OLD.bank_net_minor)) OR NEW.recovery_attempts<OLD.recovery_attempts\n          OR (OLD.state='prepared' AND NEW.state NOT IN ('prepared','submitting','cancelled','needs_review'))\n          OR (NOT reviewed AND OLD.state IN ('submitting','unknown','pending') AND NEW.state NOT IN ('submitting','unknown','pending','succeeded','failed','needs_review'))\n          OR (NOT reviewed AND OLD.state IN ('succeeded','failed','cancelled','needs_review') AND NEW.state NOT IN (OLD.state,'needs_review')) THEN RAISE EXCEPTION 'Refund submission fence is immutable'; END IF;\n      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql"
    )
    op.execute(
        "CREATE FUNCTION guard_refund_settled() RETURNS trigger AS $$ DECLARE r RECORD; BEGIN\n SELECT * INTO r FROM commerce_refund_operations WHERE id=NEW.id;\n IF r.state='succeeded' AND r.bank_paid_at IS NULL THEN RAISE EXCEPTION 'Successful refund requires bank credit'; END IF;\n IF r.bank_paid_at IS NOT NULL AND (r.submitted_at IS NULL OR r.bank_net_minor IS DISTINCT FROM r.amount_minor OR NOT EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE kind='refund' AND provenance->>'refund_id'=r.id::text) OR (SELECT count(*) FROM commerce_after_sale_settlements WHERE operation_id=r.id)<>jsonb_array_length(r.plan->'items')) THEN RAISE EXCEPTION 'Bank credit requires complete journal and quantity settlement'; END IF;\n RETURN NULL; END; $$ LANGUAGE plpgsql"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER verified_refund_settlement AFTER INSERT OR UPDATE ON commerce_refund_operations DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION guard_refund_settled()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_refund_reviews) THEN RAISE EXCEPTION 'Retain verified refund reviews'; END IF; END $$"
    )
    op.execute("DROP TRIGGER verified_refund_settlement ON commerce_refund_operations")
    op.execute("DROP FUNCTION guard_refund_settled()")
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_refund_operation() RETURNS trigger AS $$ BEGIN\n      IF TG_OP='DELETE' THEN IF pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Retain refund operation'; END IF; RETURN OLD; END IF;\n      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id FOR UPDATE;\n      IF TG_OP='INSERT' THEN\n        IF NEW.state<>'prepared' OR NEW.submitted_at IS NOT NULL OR NEW.external_operation_id IS NOT NULL\n          OR NOT EXISTS(SELECT 1 FROM commerce_refund_banks b JOIN commerce_checkout_orders o ON o.id=b.order_id WHERE b.id=NEW.bank_id AND b.order_id=NEW.order_id AND b.buyer_id=NEW.buyer_id AND o.buyer_id=NEW.buyer_id AND b.provider=NEW.provider AND b.state='confirmed')\n          OR NEW.amount_minor<>(NEW.plan->>'amount_minor')::bigint OR NEW.source_kind IS DISTINCT FROM NEW.plan->>'source_kind' OR NEW.source_id::text IS DISTINCT FROM NEW.plan->>'source_id'\n          OR NEW.amount_minor+NEW.fee_minor<>(SELECT sum((value->>'amount_minor')::bigint) FROM jsonb_array_elements(NEW.funding)) THEN RAISE EXCEPTION 'Refund scope/funding mismatch'; END IF;\n        IF EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.funding) f LEFT JOIN commerce_ledger_items i ON i.id=(f.value->>'item_id')::uuid WHERE i.id IS NULL OR i.order_id<>NEW.order_id OR (f.value->>'amount_minor')::bigint<=0) THEN RAISE EXCEPTION 'Unknown refund funding item'; END IF;\n      ELSE\n        IF (to_jsonb(NEW)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','recovery_attempts','bank_paid_at','bank_net_minor']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','recovery_attempts','bank_paid_at','bank_net_minor'])\n          OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)\n          OR (OLD.external_operation_id IS NOT NULL AND NEW.external_operation_id IS DISTINCT FROM OLD.external_operation_id)\n          OR (OLD.bank_paid_at IS NOT NULL AND (NEW.bank_paid_at IS DISTINCT FROM OLD.bank_paid_at OR NEW.bank_net_minor IS DISTINCT FROM OLD.bank_net_minor)) OR NEW.recovery_attempts<OLD.recovery_attempts\n          OR (OLD.state='prepared' AND NEW.state NOT IN ('prepared','submitting','cancelled','needs_review'))\n          OR (OLD.state IN ('submitting','unknown','pending') AND NEW.state NOT IN ('submitting','unknown','pending','succeeded','failed','needs_review'))\n          OR (OLD.state IN ('succeeded','failed','cancelled','needs_review') AND NEW.state NOT IN (OLD.state,'needs_review')) THEN RAISE EXCEPTION 'Refund submission fence is immutable'; END IF;\n      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql"
    )
    op.execute("DROP TABLE commerce_refund_reviews")
    op.execute("DROP FUNCTION guard_refund_review()")
    op.execute("ALTER TABLE commerce_refund_operations DROP COLUMN review_generation")
