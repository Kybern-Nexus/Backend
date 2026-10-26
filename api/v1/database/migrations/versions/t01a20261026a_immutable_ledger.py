"""Balanced sealed journals and immutable paid-item allocations."""

from alembic import op

revision = "t01a20261026a"
down_revision = "c02c20261026c"
branch_labels = None
depends_on = None


def upgrade():
    # The migration owns its fixed table definitions; application model changes
    # must not retroactively change this revision.
    op.execute("""CREATE TABLE commerce_ledger_journals (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      attempt_id UUID NOT NULL REFERENCES commerce_payment_attempts(id) ON DELETE CASCADE,
      source_key VARCHAR(64) NOT NULL UNIQUE, fingerprint VARCHAR(64) NOT NULL, provenance JSONB NOT NULL,
      kind VARCHAR(24) NOT NULL CHECK(kind IN ('funding','refund','sale_allocation','proceeds_transfer')),
      provider VARCHAR(60) NOT NULL, currency VARCHAR(3) NOT NULL CHECK(currency='NGN'),
      amount_minor BIGINT NOT NULL CHECK(amount_minor>0 AND amount_minor<=9007199254740991),
      entry_count INT NOT NULL CHECK(entry_count BETWEEN 2 AND 5000),
      effective_at TIMESTAMPTZ NOT NULL, recorded_at TIMESTAMPTZ NOT NULL, sealed BOOLEAN NOT NULL DEFAULT FALSE)""")
    op.execute(
        "CREATE INDEX ix_commerce_ledger_journals_order_id ON commerce_ledger_journals(order_id)"
    )
    op.execute(
        "CREATE INDEX ix_ledger_provider_recorded ON commerce_ledger_journals(provider,recorded_at,id)"
    )
    op.execute("""CREATE TABLE commerce_ledger_items (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      attempt_id UUID NOT NULL REFERENCES commerce_payment_attempts(id) ON DELETE CASCADE,
      line_key UUID NOT NULL, quantity NUMERIC(24,6) NOT NULL CHECK(quantity>0 AND quantity<=1000000000000), terms JSONB NOT NULL,
      commission_basis_minor BIGINT NOT NULL, paid_merchandise_minor BIGINT NOT NULL, commission_minor BIGINT NOT NULL,
      provider_fee_minor BIGINT NOT NULL, buyer_tax_minor BIGINT NOT NULL, seller_tax_minor BIGINT NOT NULL,
      fulfilment_minor BIGINT NOT NULL, seller_net_minor BIGINT NOT NULL, created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_ledger_order_item UNIQUE(order_id,line_key),
      CHECK(commission_basis_minor>=paid_merchandise_minor AND commission_basis_minor<=9007199254740991),
      CHECK(paid_merchandise_minor>=0 AND commission_minor>=0 AND provider_fee_minor>=0 AND buyer_tax_minor>=0 AND seller_tax_minor>=0 AND fulfilment_minor>=0 AND seller_net_minor>=0),
      CHECK(seller_net_minor::numeric+commission_minor+provider_fee_minor+seller_tax_minor=paid_merchandise_minor),
      CHECK(paid_merchandise_minor::numeric+buyer_tax_minor+fulfilment_minor<=9007199254740991))""")
    op.execute(
        "CREATE INDEX ix_commerce_ledger_items_order_id ON commerce_ledger_items(order_id)"
    )
    op.execute("""CREATE TABLE commerce_ledger_entries (
      journal_id UUID NOT NULL REFERENCES commerce_ledger_journals(id) ON DELETE CASCADE,
      ordinal INT NOT NULL CHECK(ordinal BETWEEN 1 AND 5000),
      item_id UUID REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      account VARCHAR(32) NOT NULL CHECK(account IN ('provider_clearing','provider_unallocated','seller_held','seller_disputed','seller_available','seller_processing','commission_pending','fulfilment_pending','provider_fees_payable','taxes_payable')),
      amount_minor BIGINT NOT NULL CHECK(amount_minor<>0 AND amount_minor BETWEEN -9007199254740991 AND 9007199254740991),
      PRIMARY KEY(journal_id,ordinal))""")
    op.execute(
        "CREATE INDEX ix_commerce_ledger_entries_item_id ON commerce_ledger_entries(item_id)"
    )
    op.execute("""CREATE TABLE commerce_ledger_reconciliations (
      id UUID PRIMARY KEY, provider VARCHAR(60) NOT NULL, statement_id VARCHAR(100) NOT NULL,
      fingerprint VARCHAR(64) NOT NULL, window_start TIMESTAMPTZ NOT NULL, window_end TIMESTAMPTZ NOT NULL,
      report JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_ledger_provider_statement UNIQUE(provider,statement_id), CHECK(window_end>window_start))""")
    op.execute("""CREATE FUNCTION guard_ledger_journal() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.sealed THEN RAISE EXCEPTION 'A journal must be built then sealed'; END IF;
        IF NOT EXISTS(SELECT 1 FROM commerce_payment_attempts a WHERE a.id=NEW.attempt_id AND a.order_id=NEW.order_id AND a.provider=NEW.provider) THEN RAISE EXCEPTION 'Journal payment scope mismatch'; END IF;
        RETURN NEW;
      ELSIF TG_OP='DELETE' THEN
        IF pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Ledger journal is immutable'; END IF; RETURN OLD;
      ELSE
        IF OLD.sealed OR NOT NEW.sealed OR (to_jsonb(NEW)-'sealed') IS DISTINCT FROM (to_jsonb(OLD)-'sealed') THEN RAISE EXCEPTION 'Ledger journal is immutable'; END IF;
        RETURN NEW;
      END IF; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_ledger_journal BEFORE INSERT OR UPDATE OR DELETE ON commerce_ledger_journals FOR EACH ROW EXECUTE FUNCTION guard_ledger_journal()"
    )
    op.execute("""CREATE FUNCTION guard_ledger_entry() RETURNS trigger AS $$ DECLARE j commerce_ledger_journals; BEGIN
      IF TG_OP<>'INSERT' THEN
        IF TG_OP='UPDATE' OR pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Ledger entry is immutable'; END IF; RETURN OLD;
      END IF;
      SELECT * INTO j FROM commerce_ledger_journals WHERE id=NEW.journal_id FOR UPDATE;
      IF NOT FOUND OR j.sealed THEN RAISE EXCEPTION 'Cannot append to a sealed journal'; END IF;
      IF NEW.item_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM commerce_ledger_items i WHERE i.id=NEW.item_id AND i.order_id=j.order_id AND i.attempt_id=j.attempt_id) THEN RAISE EXCEPTION 'Ledger item scope mismatch'; END IF;
      IF NEW.account LIKE 'seller_%' AND NEW.item_id IS NULL THEN RAISE EXCEPTION 'Seller proceeds need an allocated item'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_ledger_entry BEFORE INSERT OR UPDATE OR DELETE ON commerce_ledger_entries FOR EACH ROW EXECUTE FUNCTION guard_ledger_entry()"
    )
    op.execute("""CREATE FUNCTION check_ledger_balance() RETURNS trigger AS $$ DECLARE j commerce_ledger_journals; jid UUID; n BIGINT; s NUMERIC; d NUMERIC; BEGIN
      IF TG_TABLE_NAME='commerce_ledger_journals' THEN jid=COALESCE(NEW.id,OLD.id); ELSE jid=COALESCE(NEW.journal_id,OLD.journal_id); END IF;
      SELECT * INTO j FROM commerce_ledger_journals WHERE id=jid;
      IF NOT FOUND THEN RETURN NULL; END IF;
      SELECT count(*),COALESCE(sum(amount_minor),0),COALESCE(sum(CASE WHEN amount_minor>0 THEN amount_minor ELSE 0 END),0) INTO n,s,d FROM commerce_ledger_entries WHERE journal_id=jid;
      IF NOT j.sealed OR n<>j.entry_count OR s<>0 OR d<>j.amount_minor THEN RAISE EXCEPTION 'Unsealed or unbalanced ledger journal'; END IF;
      RETURN NULL; END; $$ LANGUAGE plpgsql""")
    for table in ["commerce_ledger_journals", "commerce_ledger_entries"]:
        op.execute(
            f"CREATE CONSTRAINT TRIGGER balanced_ledger AFTER INSERT OR UPDATE OR DELETE ON {table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_ledger_balance()"
        )
    for table in ["commerce_ledger_items", "commerce_ledger_reconciliations"]:
        op.execute(
            f"CREATE TRIGGER immutable_ledger_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM commerce_ledger_journals) OR EXISTS(SELECT 1 FROM commerce_ledger_items) OR EXISTS(SELECT 1 FROM commerce_ledger_reconciliations) THEN RAISE EXCEPTION 'Export and reconcile populated ledger before rollback'; END IF;
    END $$""")
    for table in [
        "commerce_ledger_reconciliations",
        "commerce_ledger_entries",
        "commerce_ledger_items",
        "commerce_ledger_journals",
    ]:
        op.drop_table(table)
    for name in ["check_ledger_balance", "guard_ledger_entry", "guard_ledger_journal"]:
        op.execute(f"DROP FUNCTION {name}()")
