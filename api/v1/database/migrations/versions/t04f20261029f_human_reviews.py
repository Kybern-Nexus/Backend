"""Human decision and original-window review audit, with default-denied staff seam."""

from alembic import op

revision = "t04f20261029f"
down_revision = "t04e20261029e"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_dispute_human_events (
      id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      actor_id UUID REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      sequence INTEGER NOT NULL,kind VARCHAR(24) NOT NULL,target_id UUID REFERENCES commerce_dispute_human_events(id) ON DELETE CASCADE,
      data JSONB NOT NULL,reason_ciphertext TEXT,occurred_at TIMESTAMPTZ NOT NULL,review_until TIMESTAMPTZ,
      CONSTRAINT uq_human_case_command UNIQUE(case_id,client_id),CONSTRAINT uq_human_case_sequence UNIQUE(case_id,sequence),
      CONSTRAINT ck_human_event_kind CHECK(sequence>0 AND kind IN ('decision','review_requested','review_accepted','review_rejected','window_elapsed')),
      CONSTRAINT ck_human_decision_clock CHECK((kind='decision' AND review_until IS NOT NULL AND review_until=occurred_at+interval '48 hours') OR (kind<>'decision' AND review_until IS NULL)),
      CONSTRAINT ck_human_event_actor CHECK((kind='window_elapsed' AND actor_id IS NULL AND reason_ciphertext IS NULL) OR (kind<>'window_elapsed' AND actor_id IS NOT NULL AND reason_ciphertext IS NOT NULL)))""")
    op.execute(
        "CREATE INDEX ix_commerce_dispute_human_events_case_id ON commerce_dispute_human_events(case_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_human_review_request ON commerce_dispute_human_events(case_id,target_id,actor_id) WHERE kind='review_requested'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_human_review_disposition ON commerce_dispute_human_events(target_id) WHERE kind IN ('review_accepted','review_rejected')"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_human_window_elapsed ON commerce_dispute_human_events(target_id) WHERE kind='window_elapsed'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_human_review_deadline ON persisted_deadlines((refs->>'decision_id')) WHERE event_type='commerce.dispute.review_due'"
    )
    op.execute("""CREATE FUNCTION guard_dispute_human_event() RETURNS trigger AS $$
    DECLARE d commerce_item_disputes%ROWTYPE;t commerce_dispute_human_events%ROWTYPE;participant BOOLEAN;
    BEGIN
      SELECT * INTO d FROM commerce_item_disputes WHERE id=NEW.case_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=d.order_id FOR UPDATE;
      IF NOT FOUND OR NEW.sequence<>COALESCE((SELECT max(sequence) FROM commerce_dispute_human_events WHERE case_id=d.id),0)+1
        OR NEW.sequence>1000 OR NEW.occurred_at<d.opened_at
        OR NEW.occurred_at<COALESCE((SELECT max(occurred_at) FROM commerce_dispute_human_events WHERE case_id=d.id),d.opened_at)
        THEN RAISE EXCEPTION 'Human review requires ordered case history'; END IF;
      participant=NEW.actor_id=d.buyer_id OR EXISTS(SELECT 1 FROM stores WHERE id=d.store_id AND owner_id=NEW.actor_id);
      IF NEW.kind='review_requested' AND NOT participant THEN RAISE EXCEPTION 'Only participants request decision review'; END IF;
      IF NEW.kind IN ('decision','review_accepted','review_rejected') AND participant THEN RAISE EXCEPTION 'A participant cannot act as human adjudicator'; END IF;
      IF NEW.target_id IS NOT NULL THEN
        SELECT * INTO t FROM commerce_dispute_human_events WHERE id=NEW.target_id AND case_id=d.id;
        IF t.id IS NULL OR NEW.occurred_at<t.occurred_at THEN RAISE EXCEPTION 'Review target must belong to this case'; END IF;
      END IF;
      IF NEW.kind IN ('review_requested','window_elapsed') AND (t.kind IS DISTINCT FROM 'decision' OR (NEW.kind='review_requested' AND NEW.occurred_at>=t.review_until) OR (NEW.kind='window_elapsed' AND NEW.occurred_at<t.review_until))
        THEN RAISE EXCEPTION 'Original decision review clock must hold'; END IF;
      IF NEW.kind IN ('review_accepted','review_rejected') AND t.kind IS DISTINCT FROM 'review_requested' THEN RAISE EXCEPTION 'Review disposition requires a request'; END IF;
      IF NEW.kind='decision' AND (jsonb_typeof(NEW.data->'outcomes') IS DISTINCT FROM 'object' OR
        (SELECT count(*) FROM jsonb_object_keys(NEW.data->'outcomes'))<>(SELECT count(*) FROM commerce_dispute_items WHERE case_id=d.id)
        OR EXISTS(SELECT 1 FROM jsonb_each_text(NEW.data->'outcomes') x WHERE x.value NOT IN ('refund_without_return','return_for_refund','keep_without_refund')
          OR NOT EXISTS(SELECT 1 FROM commerce_dispute_items i WHERE i.case_id=d.id AND i.item_id::text=x.key)))
        THEN RAISE EXCEPTION 'Human outcome must match all affected case items'; END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_dispute_human BEFORE INSERT ON commerce_dispute_human_events FOR EACH ROW EXECUTE FUNCTION guard_dispute_human_event()"
    )
    op.execute(
        "CREATE TRIGGER immutable_dispute_human BEFORE UPDATE OR DELETE ON commerce_dispute_human_events FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )


def downgrade():
    op.execute(
        """DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_dispute_human_events) THEN RAISE EXCEPTION 'Retain human decision and review audit'; END IF; END $$"""
    )
    op.drop_table("commerce_dispute_human_events")
    op.execute("DROP FUNCTION guard_dispute_human_event()")
    op.execute("DROP INDEX uq_human_review_deadline")
