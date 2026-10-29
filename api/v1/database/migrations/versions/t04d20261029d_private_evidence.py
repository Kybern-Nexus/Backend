"""Private encrypted photo evidence with participant and bounded audit guards."""

from alembic import op

revision = "t04d20261029d"
down_revision = "t04c20261028c"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_dispute_evidence (
      id UUID PRIMARY KEY, case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      entry_id UUID NOT NULL UNIQUE REFERENCES commerce_dispute_entries(id) ON DELETE CASCADE,
      actor_id UUID NOT NULL REFERENCES users(id), source_sha256 VARCHAR(64) NOT NULL,
      content_sha256 VARCHAR(64) NOT NULL,byte_length INTEGER NOT NULL,width INTEGER NOT NULL,height INTEGER NOT NULL,
      ciphertext TEXT NOT NULL,occurred_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT ck_evidence_photo_bounds CHECK(byte_length>0 AND byte_length<=524288 AND width>0 AND width<=1600 AND height>0 AND height<=1600),
      CONSTRAINT ck_evidence_envelope_bound CHECK(octet_length(ciphertext)<=1000000),
      CONSTRAINT ck_evidence_hashes CHECK(source_sha256 ~ '^[0-9a-f]{64}$' AND content_sha256 ~ '^[0-9a-f]{64}$'))""")
    op.execute(
        "CREATE INDEX ix_commerce_dispute_evidence_case_id ON commerce_dispute_evidence(case_id)"
    )
    op.execute("""CREATE FUNCTION guard_dispute_evidence() RETURNS trigger AS $$
    DECLARE d commerce_item_disputes%ROWTYPE;
    BEGIN
      SELECT * INTO d FROM commerce_item_disputes WHERE id=NEW.case_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=d.order_id FOR UPDATE;
      IF NOT EXISTS(SELECT 1 FROM commerce_dispute_entries e WHERE e.id=NEW.entry_id AND e.case_id=d.id
        AND e.actor_id=NEW.actor_id AND e.kind='statement' AND e.occurred_at=NEW.occurred_at)
        THEN RAISE EXCEPTION 'Evidence requires a scoped participant statement'; END IF;
      IF (SELECT count(*) FROM commerce_dispute_evidence WHERE case_id=d.id)>=8 OR
        (SELECT count(*) FROM commerce_dispute_evidence p JOIN commerce_item_disputes c ON c.id=p.case_id WHERE c.order_id=d.order_id)>=16
        THEN RAISE EXCEPTION 'Evidence photo capacity exceeded'; END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_dispute_evidence BEFORE INSERT ON commerce_dispute_evidence FOR EACH ROW EXECUTE FUNCTION guard_dispute_evidence()"
    )
    op.execute(
        "CREATE TRIGGER immutable_dispute_evidence BEFORE UPDATE OR DELETE ON commerce_dispute_evidence FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )


def downgrade():
    op.execute(
        """DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_dispute_evidence) THEN RAISE EXCEPTION 'Retain private dispute evidence audit'; END IF; END $$"""
    )
    op.drop_table("commerce_dispute_evidence")
    op.execute("DROP FUNCTION guard_dispute_evidence()")
