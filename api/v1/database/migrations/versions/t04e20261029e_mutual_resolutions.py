"""Explicit mutual case resolution without financial execution."""

from alembic import op

revision = "t04e20261029e"
down_revision = "t04d20261029d"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_dispute_resolution_proposals (
      id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      entry_id UUID NOT NULL UNIQUE REFERENCES commerce_dispute_entries(id) ON DELETE CASCADE,
      actor_id UUID NOT NULL REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      outcome VARCHAR(32) NOT NULL,policy_version VARCHAR(40) NOT NULL,created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_resolution_proposal_command UNIQUE(case_id,client_id),
      CONSTRAINT ck_resolution_outcome CHECK(outcome IN ('refund_without_return','return_for_refund','keep_without_refund') AND policy_version='dispute-resolution-v1'))""")
    op.execute(
        "CREATE INDEX ix_commerce_dispute_resolution_proposals_case_id ON commerce_dispute_resolution_proposals(case_id)"
    )
    op.execute("""CREATE TABLE commerce_dispute_resolution_acceptances (
      id UUID PRIMARY KEY,case_id UUID NOT NULL UNIQUE REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      proposal_id UUID NOT NULL UNIQUE REFERENCES commerce_dispute_resolution_proposals(id) ON DELETE CASCADE,
      entry_id UUID NOT NULL UNIQUE REFERENCES commerce_dispute_entries(id) ON DELETE CASCADE,
      actor_id UUID NOT NULL REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,accepted_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_resolution_accept_command UNIQUE(case_id,client_id))""")
    op.execute("""CREATE FUNCTION guard_mutual_resolution() RETURNS trigger AS $$
    DECLARE d commerce_item_disputes%ROWTYPE;p commerce_dispute_resolution_proposals%ROWTYPE;
      e commerce_dispute_entries%ROWTYPE;pe commerce_dispute_entries%ROWTYPE;latest_id UUID;
    BEGIN
      SELECT * INTO d FROM commerce_item_disputes WHERE id=NEW.case_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=d.order_id FOR UPDATE;
      SELECT * INTO e FROM commerce_dispute_entries WHERE id=NEW.entry_id AND case_id=d.id AND actor_id=NEW.actor_id AND kind='statement';
      IF e.id IS NULL OR e.client_id<>NEW.client_id OR e.fingerprint<>NEW.fingerprint
        THEN RAISE EXCEPTION 'Resolution requires a scoped participant audit entry'; END IF;
      IF EXISTS(SELECT 1 FROM commerce_dispute_resolution_acceptances WHERE case_id=d.id)
        THEN RAISE EXCEPTION 'Resolution already agreed'; END IF;
      IF TG_TABLE_NAME='commerce_dispute_resolution_proposals' THEN
        IF NEW.created_at<>e.occurred_at OR (SELECT count(*) FROM commerce_dispute_resolution_proposals WHERE case_id=d.id)>=100
          THEN RAISE EXCEPTION 'Resolution proposal bounds invalid'; END IF;
      ELSE
        SELECT * INTO p FROM commerce_dispute_resolution_proposals WHERE id=NEW.proposal_id AND case_id=d.id;
        SELECT * INTO pe FROM commerce_dispute_entries WHERE id=p.entry_id;
        SELECT r.id INTO latest_id FROM commerce_dispute_resolution_proposals r JOIN commerce_dispute_entries z ON z.id=r.entry_id
          WHERE r.case_id=d.id ORDER BY z.sequence DESC LIMIT 1;
        IF p.id IS NULL OR p.id<>latest_id OR p.actor_id=NEW.actor_id OR e.sequence<>pe.sequence+1
          OR e.sequence<>(SELECT max(sequence) FROM commerce_dispute_entries WHERE case_id=d.id)
          OR NEW.accepted_at<>e.occurred_at OR NEW.accepted_at<p.created_at
          THEN RAISE EXCEPTION 'Resolution requires latest unchanged scope and the other participant'; END IF;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    for table in [
        "commerce_dispute_resolution_proposals",
        "commerce_dispute_resolution_acceptances",
    ]:
        op.execute(
            f"CREATE TRIGGER scoped_mutual_resolution BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION guard_mutual_resolution()"
        )
        op.execute(
            f"CREATE TRIGGER immutable_mutual_resolution BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_dispute_resolution_proposals) OR EXISTS(SELECT 1 FROM commerce_dispute_resolution_acceptances)
      THEN RAISE EXCEPTION 'Retain mutual resolution audit history'; END IF; END $$""")
    op.drop_table("commerce_dispute_resolution_acceptances")
    op.drop_table("commerce_dispute_resolution_proposals")
    op.execute("DROP FUNCTION guard_mutual_resolution()")
