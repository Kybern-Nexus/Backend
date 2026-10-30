"""Human-reviewed corrections preserve physical return facts without duplicate parcels."""

from alembic import op

revision = "t05c20261029c"
down_revision = "t05b20261029b"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "\nCREATE TABLE commerce_return_completions (\n\tid UUID NOT NULL, \n\tcase_id UUID NOT NULL, \n\titem_id UUID NOT NULL, \n\tquantity NUMERIC(24, 6) NOT NULL, \n\tevidence_id UUID, \n\thuman_decision_id UUID, \n\tcompleted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_return_completion_item UNIQUE (case_id, item_id), \n\tCONSTRAINT ck_return_completion_evidence CHECK (quantity>0 AND ((evidence_id IS NOT NULL)::int+(human_decision_id IS NOT NULL)::int)=1), \n\tFOREIGN KEY(case_id) REFERENCES commerce_item_disputes (id) ON DELETE CASCADE, \n\tFOREIGN KEY(item_id) REFERENCES commerce_ledger_items (id) ON DELETE CASCADE, \n\tFOREIGN KEY(evidence_id) REFERENCES commerce_return_events (id) ON DELETE CASCADE, \n\tFOREIGN KEY(human_decision_id) REFERENCES commerce_dispute_human_events (id) ON DELETE CASCADE\n)\n\n"
    )
    for name in ["accept", "delivery", "response", "elapsed"]:
        op.execute(f"DROP INDEX uq_return_{name}")
    op.execute(
        "CREATE UNIQUE INDEX uq_return_accept ON commerce_return_events(case_id,COALESCE(data->>'phase','initial')) WHERE kind='accepted'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_return_delivery ON commerce_return_events(target_id) WHERE kind='delivery_verified'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_return_response ON commerce_return_events(target_id) WHERE kind IN ('seller_confirmed','seller_problem')"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_return_elapsed ON commerce_return_events(target_id) WHERE kind='window_elapsed'"
    )
    op.execute("""CREATE OR REPLACE FUNCTION guard_return_event() RETURNS trigger AS $$
    DECLARE buyer UUID;seller UUID;oid UUID;target RECORD;latest TIMESTAMPTZ;entry RECORD;source UUID;outcomes JSONB;phase TEXT;expected_payer TEXT;
    BEGIN
      SELECT c.buyer_id,s.owner_id,c.order_id INTO buyer,seller,oid FROM commerce_item_disputes c JOIN stores s ON s.id=c.store_id WHERE c.id=NEW.case_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=oid AND status='paid' FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Return requires paid case'; END IF;
      SELECT max(t) INTO latest FROM (SELECT opened_at t FROM commerce_item_disputes WHERE id=NEW.case_id UNION ALL SELECT occurred_at FROM commerce_return_events WHERE case_id=NEW.case_id UNION ALL SELECT occurred_at FROM commerce_dispute_entries WHERE case_id=NEW.case_id UNION ALL SELECT occurred_at FROM commerce_dispute_human_events WHERE case_id=NEW.case_id) times;
      IF NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_return_events WHERE case_id=NEW.case_id),0)+1 OR NEW.occurred_at<latest OR jsonb_typeof(NEW.data) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION 'Return history must be ordered'; END IF;
      IF NEW.kind IN ('proposed','seller_confirmed','seller_problem') AND NEW.actor_id IS DISTINCT FROM seller THEN RAISE EXCEPTION 'Store owner action required'; END IF;
      IF NEW.kind='accepted' AND NEW.actor_id IS DISTINCT FROM buyer THEN RAISE EXCEPTION 'Buyer acceptance required'; END IF;
      IF NEW.kind IN ('delivery_verified','window_elapsed') AND NEW.actor_id IS NOT NULL THEN RAISE EXCEPTION 'Verified work is server-owned'; END IF;
      IF (NEW.kind IN ('proposed','seller_problem')) IS DISTINCT FROM (NEW.ciphertext IS NOT NULL) THEN RAISE EXCEPTION 'Private return text required'; END IF;
      phase=COALESCE(NEW.data->>'phase','initial');
      IF NEW.kind='proposed' THEN
        IF NEW.target_id IS NOT NULL OR EXISTS(SELECT 1 FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='accepted' AND COALESCE(data->>'phase','initial')=phase)
          OR (SELECT count(*) FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='proposed' AND COALESCE(data->>'phase','initial')=phase)>=50
          OR jsonb_typeof(NEW.data->'items') IS DISTINCT FROM 'array' OR jsonb_array_length(NEW.data->'items')=0 THEN RAISE EXCEPTION 'Current pending return scope required'; END IF;
        IF phase<>'initial' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_human_events h WHERE h.id::text=phase AND h.case_id=NEW.case_id AND h.kind='decision' AND h.data->>'return_resolution'='replace_arrangements' AND h.review_until<=NEW.occurred_at) THEN RAISE EXCEPTION 'Human-reviewed correction required'; END IF;
        expected_payer='seller_or_responsible_provider';
        IF (SELECT c.reason='change_of_mind' AND COALESCE((o.snapshot->'return_policy'->'terms'->>'buyer_pays_return')::boolean,false) FROM commerce_item_disputes c JOIN commerce_checkout_orders o ON o.id=c.order_id WHERE c.id=NEW.case_id) THEN expected_payer='buyer'; END IF;
        IF NEW.data->>'shipping_payer' IS DISTINCT FROM expected_payer THEN RAISE EXCEPTION 'Frozen return payer required'; END IF;
        SELECT id,data->'outcomes' INTO source,outcomes FROM commerce_dispute_human_events WHERE case_id=NEW.case_id AND kind='decision' ORDER BY sequence DESC LIMIT 1;
        IF source IS NULL THEN SELECT p.id,jsonb_object_agg(i.item_id::text,p.outcome) INTO source,outcomes FROM commerce_dispute_resolution_acceptances a JOIN commerce_dispute_resolution_proposals p ON p.id=a.proposal_id JOIN commerce_dispute_items i ON i.case_id=a.case_id WHERE a.case_id=NEW.case_id GROUP BY p.id; END IF;
        IF source IS NULL OR NEW.data->>'source_id' IS DISTINCT FROM source::text OR jsonb_array_length(NEW.data->'items')<>(SELECT count(*) FROM jsonb_each_text(outcomes) x WHERE value='return_for_refund' AND NOT EXISTS(SELECT 1 FROM commerce_return_completions r WHERE r.case_id=NEW.case_id AND r.item_id::text=x.key)) THEN RAISE EXCEPTION 'Exact remaining return outcome required'; END IF;
        FOR entry IN SELECT value FROM jsonb_array_elements(NEW.data->'items') LOOP
          IF outcomes->>(entry.value->>'item_id') IS DISTINCT FROM 'return_for_refund' OR NOT EXISTS(SELECT 1 FROM commerce_dispute_items WHERE case_id=NEW.case_id AND item_id=(entry.value->>'item_id')::uuid AND quantity=(entry.value->>'quantity')::numeric) OR EXISTS(SELECT 1 FROM commerce_return_completions WHERE case_id=NEW.case_id AND item_id=(entry.value->>'item_id')::uuid) THEN RAISE EXCEPTION 'Unknown, completed or changed return item'; END IF;
        END LOOP;
        IF (SELECT count(DISTINCT value->>'item_id') FROM jsonb_array_elements(NEW.data->'items'))<>jsonb_array_length(NEW.data->'items') THEN RAISE EXCEPTION 'Duplicate return item'; END IF;
      ELSE
        SELECT * INTO target FROM commerce_return_events WHERE id=NEW.target_id;
        IF target.id IS NULL OR target.case_id<>NEW.case_id THEN RAISE EXCEPTION 'Return target outside case'; END IF;
        IF NEW.kind='accepted' AND (target.kind<>'proposed' OR COALESCE(target.data->>'phase','initial')<>phase OR target.sequence<>(SELECT max(sequence) FROM commerce_return_events WHERE case_id=NEW.case_id AND kind='proposed' AND COALESCE(data->>'phase','initial')=phase)) THEN RAISE EXCEPTION 'Latest phase proposal required'; END IF;
        IF NEW.kind IN ('delivery_verified','seller_confirmed','seller_problem') AND target.kind<>'accepted' THEN RAISE EXCEPTION 'Accepted return scope required'; END IF;
        IF NEW.kind='window_elapsed' AND (target.kind<>'delivery_verified' OR NEW.occurred_at<target.due_at OR EXISTS(SELECT 1 FROM commerce_return_events WHERE case_id=NEW.case_id AND kind IN ('seller_confirmed','seller_problem') AND target_id=target.target_id)) THEN RAISE EXCEPTION 'Original unanswered return window required'; END IF;
      END IF;
      IF NEW.kind='delivery_verified' THEN
        IF NEW.data->>'delivered_at' IS NULL OR NEW.data->>'provider' IS NULL OR NEW.data->>'evidence_digest' IS NULL OR NEW.due_at IS NULL OR NEW.due_at<>NEW.occurred_at+interval '72 hours' OR (NEW.data->>'delivered_at')::timestamptz<target.occurred_at OR (NEW.data->>'delivered_at')::timestamptz>NEW.occurred_at THEN RAISE EXCEPTION 'Original verified delivery clock required'; END IF;
      ELSIF NEW.due_at IS NOT NULL THEN RAISE EXCEPTION 'Only verified delivery owns clock'; END IF;
      IF NEW.kind='seller_problem' AND EXISTS(SELECT 1 FROM commerce_return_events WHERE kind='delivery_verified' AND target_id=NEW.target_id AND due_at<=NEW.occurred_at) THEN RAISE EXCEPTION 'Return problem window elapsed'; END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE FUNCTION guard_return_completion() RETURNS trigger AS $$ DECLARE eventrow RECORD;arrangement RECORD;proposal RECORD;humanrow RECORD;BEGIN
      PERFORM 1 FROM commerce_item_disputes WHERE id=NEW.case_id FOR UPDATE;
      IF NOT EXISTS(SELECT 1 FROM commerce_dispute_items WHERE case_id=NEW.case_id AND item_id=NEW.item_id AND quantity=NEW.quantity) THEN RAISE EXCEPTION 'Exact case quantity required'; END IF;
      IF NEW.evidence_id IS NOT NULL THEN
        SELECT * INTO eventrow FROM commerce_return_events WHERE id=NEW.evidence_id;
        SELECT * INTO arrangement FROM commerce_return_events WHERE id=eventrow.target_id;
        SELECT * INTO proposal FROM commerce_return_events WHERE id=arrangement.target_id;
        IF eventrow.case_id<>NEW.case_id OR eventrow.kind NOT IN ('seller_confirmed','delivery_verified') OR NOT proposal.data->'items' @> jsonb_build_array(jsonb_build_object('item_id',NEW.item_id::text)) OR eventrow.occurred_at>NEW.completed_at THEN RAISE EXCEPTION 'Scoped return receipt required'; END IF;
        IF eventrow.kind='delivery_verified' AND (eventrow.due_at>NEW.completed_at OR EXISTS(SELECT 1 FROM commerce_return_events WHERE target_id=arrangement.id AND kind='seller_problem')) THEN RAISE EXCEPTION 'Return receipt remains disputed'; END IF;
      ELSE
        SELECT * INTO humanrow FROM commerce_dispute_human_events WHERE id=NEW.human_decision_id;
        IF humanrow.case_id<>NEW.case_id OR humanrow.kind<>'decision' OR humanrow.data->>'return_resolution' IS DISTINCT FROM 'accept_received_return' OR humanrow.review_until>NEW.completed_at THEN RAISE EXCEPTION 'Reviewed human receipt resolution required'; END IF;
        IF EXISTS(SELECT 1 FROM commerce_dispute_human_events r WHERE r.target_id=humanrow.id AND r.kind='review_requested' AND NOT EXISTS(SELECT 1 FROM commerce_dispute_human_events a WHERE a.target_id=r.id AND a.kind='review_rejected')) THEN RAISE EXCEPTION 'Human return review is unresolved'; END IF;
        IF NOT EXISTS(SELECT 1 FROM commerce_return_events a JOIN commerce_return_events p ON p.id=a.target_id WHERE a.case_id=NEW.case_id AND a.kind='accepted' AND humanrow.data->'return_arrangement_ids' ? a.id::text AND p.data->'items' @> jsonb_build_array(jsonb_build_object('item_id',NEW.item_id::text))) THEN RAISE EXCEPTION 'Human receipt must name actual returned items'; END IF;
      END IF;RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_return_completion BEFORE INSERT ON commerce_return_completions FOR EACH ROW EXECUTE FUNCTION guard_return_completion()"
    )
    op.execute(
        "CREATE TRIGGER immutable_return_completion BEFORE UPDATE OR DELETE ON commerce_return_completions FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_return_completions) OR EXISTS(SELECT 1 FROM commerce_return_events WHERE COALESCE(data->>'phase','initial')<>'initial') THEN RAISE EXCEPTION 'Retain corrected return evidence'; END IF; END $$"
    )
    op.drop_table("commerce_return_completions")
    op.execute("DROP FUNCTION guard_return_completion()")
    for name in ["accept", "delivery", "response", "elapsed"]:
        op.execute(f"DROP INDEX uq_return_{name}")
    for name, predicate in [
        ("accept", "kind='accepted'"),
        ("delivery", "kind='delivery_verified'"),
        ("response", "kind IN ('seller_confirmed','seller_problem')"),
        ("elapsed", "kind='window_elapsed'"),
    ]:
        op.execute(
            f"CREATE UNIQUE INDEX uq_return_{name} ON commerce_return_events(case_id) WHERE {predicate}"
        )
    import inspect, re
    from importlib import import_module

    parent = import_module(
        "api.v1.database.migrations.versions.t05a20261029a_return_arrangements"
    )
    statement = re.search(
        r"CREATE FUNCTION guard_return_event\(\).*?LANGUAGE plpgsql",
        inspect.getsource(parent),
        re.S,
    ).group(0)
    statement = statement.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
    statement = statement.replace(
        "NEW.data->>'shipping_payer' IS DISTINCT FROM 'seller_or_responsible_provider'",
        "NEW.data->>'shipping_payer' NOT IN ('seller_or_responsible_provider','buyer')",
    )
    op.execute(statement)
