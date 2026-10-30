"""Immutable participant return arrangements and original receipt window."""

from alembic import op

revision = "t05a20261029a"
down_revision = "t04g20261029g"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_return_events (
      id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      actor_id UUID REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      sequence INTEGER NOT NULL,kind VARCHAR(24) NOT NULL,target_id UUID REFERENCES commerce_return_events(id) ON DELETE CASCADE,
      data JSONB NOT NULL,ciphertext TEXT,occurred_at TIMESTAMPTZ NOT NULL,due_at TIMESTAMPTZ,
      CONSTRAINT uq_return_command UNIQUE(case_id,client_id),CONSTRAINT uq_return_sequence UNIQUE(case_id,sequence),
      CONSTRAINT ck_return_kind CHECK(sequence>0 AND kind IN ('proposed','accepted','delivery_verified','seller_confirmed','seller_problem','window_elapsed')))""")
    op.execute(
        "CREATE INDEX ix_commerce_return_events_case_id ON commerce_return_events(case_id)"
    )
    for name, predicate in [
        ("accept", "kind='accepted'"),
        ("delivery", "kind='delivery_verified'"),
        ("response", "kind IN ('seller_confirmed','seller_problem')"),
        ("elapsed", "kind='window_elapsed'"),
    ]:
        op.execute(
            f"CREATE UNIQUE INDEX uq_return_{name} ON commerce_return_events(case_id) WHERE {predicate}"
        )
    op.execute("""CREATE FUNCTION guard_return_event() RETURNS trigger AS $$
    DECLARE buyer UUID;seller UUID;oid UUID;target RECORD;latest TIMESTAMPTZ;entry RECORD;source UUID;outcomes JSONB;
    BEGIN
      SELECT c.buyer_id,s.owner_id,c.order_id INTO buyer,seller,oid FROM commerce_item_disputes c JOIN stores s ON s.id=c.store_id WHERE c.id=NEW.case_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=oid AND status='paid' FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Return requires a paid scoped case'; END IF;
      SELECT max(t) INTO latest FROM (
        SELECT opened_at t FROM commerce_item_disputes WHERE id=NEW.case_id UNION ALL
        SELECT occurred_at FROM commerce_return_events WHERE case_id=NEW.case_id UNION ALL
        SELECT occurred_at FROM commerce_dispute_entries WHERE case_id=NEW.case_id UNION ALL
        SELECT occurred_at FROM commerce_dispute_human_events WHERE case_id=NEW.case_id) times;
      IF NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_return_events WHERE case_id=NEW.case_id),0)+1
        OR NEW.occurred_at<latest OR jsonb_typeof(NEW.data) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION 'Return history must be ordered'; END IF;
      IF NEW.kind IN ('proposed','seller_confirmed','seller_problem') THEN
        IF NEW.actor_id IS DISTINCT FROM seller THEN RAISE EXCEPTION 'Store owner return action required'; END IF;
      ELSIF NEW.kind='accepted' THEN
        IF NEW.actor_id IS DISTINCT FROM buyer THEN RAISE EXCEPTION 'Buyer return acceptance required'; END IF;
      ELSIF NEW.actor_id IS NOT NULL THEN RAISE EXCEPTION 'Verified return work is server-owned'; END IF;
      IF (NEW.kind IN ('proposed','seller_problem')) IS DISTINCT FROM (NEW.ciphertext IS NOT NULL)
        THEN RAISE EXCEPTION 'Private return text required'; END IF;
      IF NEW.kind='proposed' THEN
        IF NEW.target_id IS NOT NULL OR EXISTS(SELECT 1 FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='accepted')
          OR (SELECT count(*) FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='proposed')>=50
          OR NEW.data->>'shipping_payer' IS DISTINCT FROM 'seller_or_responsible_provider'
          OR jsonb_typeof(NEW.data->'items') IS DISTINCT FROM 'array' OR jsonb_array_length(NEW.data->'items')=0
          THEN RAISE EXCEPTION 'Current seller-paid return scope required'; END IF;
        SELECT id,data->'outcomes' INTO source,outcomes FROM commerce_dispute_human_events WHERE case_id=NEW.case_id AND kind='decision' ORDER BY sequence DESC LIMIT 1;
        IF source IS NULL THEN
          SELECT p.id,jsonb_object_agg(i.item_id::text,p.outcome) INTO source,outcomes FROM commerce_dispute_resolution_acceptances a JOIN commerce_dispute_resolution_proposals p ON p.id=a.proposal_id JOIN commerce_dispute_items i ON i.case_id=a.case_id WHERE a.case_id=NEW.case_id GROUP BY p.id;
        END IF;
        IF source IS NULL OR NEW.data->>'source_id' IS DISTINCT FROM source::text
          OR jsonb_array_length(NEW.data->'items')<>(SELECT count(*) FROM jsonb_each_text(outcomes) WHERE value='return_for_refund') THEN RAISE EXCEPTION 'Return must match exact current outcome'; END IF;
        FOR entry IN SELECT value FROM jsonb_array_elements(NEW.data->'items') LOOP
          IF outcomes->>(entry.value->>'item_id') IS DISTINCT FROM 'return_for_refund' OR NOT EXISTS(SELECT 1 FROM commerce_dispute_items WHERE case_id=NEW.case_id AND item_id=(entry.value->>'item_id')::uuid AND quantity=(entry.value->>'quantity')::numeric)
            THEN RAISE EXCEPTION 'Return quantity must match case'; END IF;
        END LOOP;
        IF (SELECT count(DISTINCT value->>'item_id') FROM jsonb_array_elements(NEW.data->'items'))<>jsonb_array_length(NEW.data->'items') THEN RAISE EXCEPTION 'Duplicate return item'; END IF;
      ELSE
        SELECT * INTO target FROM commerce_return_events WHERE id=NEW.target_id;
        IF target.id IS NULL OR target.case_id<>NEW.case_id THEN RAISE EXCEPTION 'Return target is outside case'; END IF;
        IF NEW.kind='accepted' AND (target.kind<>'proposed' OR target.sequence<>(SELECT max(sequence) FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='proposed')) THEN RAISE EXCEPTION 'Latest return proposal required'; END IF;
        IF NEW.kind IN ('delivery_verified','seller_confirmed','seller_problem') AND target.kind<>'accepted' THEN RAISE EXCEPTION 'Accepted return scope required'; END IF;
        IF NEW.kind='window_elapsed' AND (target.kind<>'delivery_verified' OR NEW.occurred_at<target.due_at OR EXISTS(SELECT 1 FROM commerce_return_events WHERE case_id=NEW.case_id AND kind IN ('seller_confirmed','seller_problem'))) THEN RAISE EXCEPTION 'Original return window must be due and unanswered'; END IF;
      END IF;
      IF NEW.kind='delivery_verified' THEN
        IF NEW.data->>'delivered_at' IS NULL OR NEW.data->>'provider' IS NULL OR NEW.data->>'evidence_digest' IS NULL OR NEW.due_at IS NULL OR NEW.due_at<>NEW.occurred_at+interval '72 hours'
          OR (NEW.data->>'delivered_at')::timestamptz<target.occurred_at
          OR (NEW.data->>'delivered_at')::timestamptz>NEW.occurred_at THEN RAISE EXCEPTION 'Original verified return clock required'; END IF;
      ELSIF NEW.due_at IS NOT NULL THEN RAISE EXCEPTION 'Only verified delivery owns return deadline'; END IF;
      IF NEW.kind='seller_problem' AND EXISTS(SELECT 1 FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='delivery_verified' AND due_at<=NEW.occurred_at) THEN RAISE EXCEPTION 'Return problem window elapsed'; END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_return_event BEFORE INSERT ON commerce_return_events FOR EACH ROW EXECUTE FUNCTION guard_return_event()"
    )
    op.execute(
        "CREATE TRIGGER immutable_return_event BEFORE UPDATE OR DELETE ON commerce_return_events FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_return_events) THEN RAISE EXCEPTION 'Retain return audit'; END IF; END $$"
    )
    op.drop_table("commerce_return_events")
    op.execute("DROP FUNCTION guard_return_event()")
