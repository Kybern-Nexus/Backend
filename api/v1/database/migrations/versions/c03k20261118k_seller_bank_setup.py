"""Encrypted merchant bank setup and consent; never payout/KYC approval."""

from alembic import op

revision = "c03k20261118k"
down_revision = "c03j20261118j"
branch_labels = None
depends_on = None
DDL = [
    "\nCREATE TABLE payluk_bank_directory (\n\tcredential_scope VARCHAR(64) NOT NULL, \n\tentries JSONB NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (credential_scope)\n)\n\n",
    "\nCREATE TABLE payluk_seller_banks (\n\tid UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tuser_id UUID NOT NULL, \n\tbinding_id UUID NOT NULL, \n\tmerchant_id BIGINT NOT NULL, \n\tcredential_scope VARCHAR(64) NOT NULL, \n\tprofile_digest VARCHAR(64) NOT NULL, \n\tclient_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\towner_type VARCHAR(16) NOT NULL, \n\tnotice_version VARCHAR(96) NOT NULL, \n\tciphertext TEXT NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tattempts INTEGER NOT NULL, \n\tclaim_id UUID, \n\tlease_until TIMESTAMP WITH TIME ZONE, \n\treason VARCHAR(40), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_seller_bank_command UNIQUE (store_id, client_id), \n\tCONSTRAINT ck_seller_bank_state CHECK (merchant_id>0 AND attempts BETWEEN 0 AND 3 AND owner_type IN ('individual','business') AND state IN ('resolving','resolved','confirmed','review') AND (state!='confirmed' OR confirmed_at IS NOT NULL)), \n\tFOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(binding_id) REFERENCES payluk_customer_bindings (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_seller_bank_latest ON payluk_seller_banks (store_id, user_id, created_at, id)",
    "\nCREATE TABLE payluk_seller_bank_audit (\n\tid UUID NOT NULL, \n\tbank_id UUID NOT NULL, \n\tactor_id UUID NOT NULL, \n\tkind VARCHAR(24) NOT NULL, \n\treason VARCHAR(40), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_seller_bank_audit_kind CHECK (kind IN ('requested','resolved','confirmed','unavailable','review')), \n\tFOREIGN KEY(bank_id) REFERENCES payluk_seller_banks (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE RESTRICT\n)\n\n",
    "CREATE INDEX ix_payluk_seller_bank_audit_bank_id ON payluk_seller_bank_audit (bank_id)",
    "\nCREATE TABLE payluk_seller_profile_consents (\n\tid UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tuser_id UUID NOT NULL, \n\tclient_id UUID NOT NULL, \n\tversion VARCHAR(96) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_seller_profile_consent UNIQUE (store_id, client_id), \n\tFOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT\n)\n\n",
]


def upgrade():
    for statement in DDL:
        op.execute(statement)
    op.execute("""CREATE FUNCTION guard_seller_bank() RETURNS trigger AS $$ BEGIN
      IF ROW(NEW.id,NEW.store_id,NEW.user_id,NEW.binding_id,NEW.merchant_id,NEW.credential_scope,NEW.profile_digest,NEW.client_id,NEW.fingerprint,NEW.owner_type,NEW.notice_version,NEW.created_at,NEW.expires_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.store_id,OLD.user_id,OLD.binding_id,OLD.merchant_id,OLD.credential_scope,OLD.profile_digest,OLD.client_id,OLD.fingerprint,OLD.owner_type,OLD.notice_version,OLD.created_at,OLD.expires_at)
        OR NEW.attempts<OLD.attempts
        OR (OLD.state IN ('resolved','confirmed','review') AND NEW.ciphertext IS DISTINCT FROM OLD.ciphertext)
        OR (OLD.state='review' AND NEW.state<>'review')
        OR (OLD.state='confirmed' AND NEW.state<>'confirmed')
        OR (OLD.state='resolved' AND NEW.state NOT IN ('resolved','confirmed'))
        OR (OLD.confirmed_at IS NOT NULL AND NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at)
      THEN RAISE EXCEPTION 'Payout bank identity and resolved details are immutable'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER seller_bank_immutable BEFORE UPDATE ON payluk_seller_banks FOR EACH ROW EXECUTE FUNCTION guard_seller_bank()"
    )
    op.execute("""CREATE FUNCTION guard_seller_bank_audit() RETURNS trigger AS $$ BEGIN
      RAISE EXCEPTION 'Bank setup audit/consent records are immutable'; END; $$ LANGUAGE plpgsql""")
    for table in ("payluk_seller_bank_audit", "payluk_seller_profile_consents"):
        op.execute(
            "CREATE TRIGGER seller_bank_audit_immutable BEFORE UPDATE ON "
            + table
            + " FOR EACH ROW EXECUTE FUNCTION guard_seller_bank_audit()"
        )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_seller_banks) OR EXISTS(SELECT 1 FROM payluk_seller_profile_consents)
      THEN RAISE EXCEPTION 'Retained merchant bank setup prevents downgrade'; END IF; END $$""")
    for table in (
        "payluk_seller_bank_audit",
        "payluk_seller_profile_consents",
        "payluk_seller_banks",
        "payluk_bank_directory",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_seller_bank()")
    op.execute("DROP FUNCTION guard_seller_bank_audit()")
