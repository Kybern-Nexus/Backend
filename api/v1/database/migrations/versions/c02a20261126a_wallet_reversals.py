"""Canonical buyer withdrawal reversals preserve receipt history and restore gross cash."""

from alembic import op

revision = "c02a20261126a"
down_revision = "r03b20261125c"
branch_labels = None
depends_on = None

OLD_GUARD = "CREATE OR REPLACE FUNCTION guard_buyer_wallet_withdrawal() RETURNS trigger AS $$ BEGIN\n      IF ROW(NEW.id,NEW.reference,NEW.buyer_id,NEW.binding_id,NEW.bank_id,NEW.client_id,NEW.credential_scope,NEW.bank_digest,NEW.amount_minor,NEW.expires_at,NEW.created_at)\n        IS DISTINCT FROM ROW(OLD.id,OLD.reference,OLD.buyer_id,OLD.binding_id,OLD.bank_id,OLD.client_id,OLD.credential_scope,OLD.bank_digest,OLD.amount_minor,OLD.expires_at,OLD.created_at)\n        OR (OLD.provider_id IS NOT NULL AND ROW(NEW.provider_id,NEW.fee_minor,NEW.reserved_minor,NEW.quote_version)\n          IS DISTINCT FROM ROW(OLD.provider_id,OLD.fee_minor,OLD.reserved_minor,OLD.quote_version))\n        OR (OLD.confirmed_at IS NOT NULL AND ROW(NEW.confirmed_at,NEW.confirmation_id) IS DISTINCT FROM ROW(OLD.confirmed_at,OLD.confirmation_id))\n        OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)\n        OR (OLD.paid_at IS NOT NULL AND NEW.paid_at IS DISTINCT FROM OLD.paid_at)\n        OR (OLD.state IN ('failed','expired','review') AND NEW.state<>OLD.state)\n        OR (OLD.state='succeeded' AND NEW.state NOT IN ('succeeded','review'))\n      THEN RAISE EXCEPTION 'Buyer wallet withdrawal fence is immutable'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"
NEW_GUARD = "CREATE OR REPLACE FUNCTION guard_buyer_wallet_withdrawal() RETURNS trigger AS $$ BEGIN\n      IF ROW(NEW.id,NEW.reference,NEW.buyer_id,NEW.binding_id,NEW.bank_id,NEW.client_id,NEW.credential_scope,NEW.bank_digest,NEW.amount_minor,NEW.expires_at,NEW.created_at)\n        IS DISTINCT FROM ROW(OLD.id,OLD.reference,OLD.buyer_id,OLD.binding_id,OLD.bank_id,OLD.client_id,OLD.credential_scope,OLD.bank_digest,OLD.amount_minor,OLD.expires_at,OLD.created_at)\n        OR (OLD.provider_id IS NOT NULL AND ROW(NEW.provider_id,NEW.fee_minor,NEW.reserved_minor,NEW.quote_version)\n          IS DISTINCT FROM ROW(OLD.provider_id,OLD.fee_minor,OLD.reserved_minor,OLD.quote_version))\n        OR (OLD.confirmed_at IS NOT NULL AND ROW(NEW.confirmed_at,NEW.confirmation_id) IS DISTINCT FROM ROW(OLD.confirmed_at,OLD.confirmation_id))\n        OR (OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at)\n        OR (OLD.paid_at IS NOT NULL AND NEW.paid_at IS DISTINCT FROM OLD.paid_at)\n        OR (OLD.state IN ('failed','expired','review','reversed') AND NEW.state<>OLD.state)\n        OR (OLD.state='succeeded' AND NEW.state NOT IN ('succeeded','reversed','review'))\n      THEN RAISE EXCEPTION 'Buyer wallet withdrawal fence is immutable'; END IF;\n      RETURN NEW; END; $$ LANGUAGE plpgsql"
OLD_STATE = "amount_minor>=100000 AND reserved_minor>=amount_minor AND (fee_minor IS NULL OR fee_minor>=0) AND state IN ('quoting','quote_unknown','quoted','confirmed','submitting','unknown','pending','succeeded','failed','review','expired')"
NEW_STATE = "amount_minor>=100000 AND reserved_minor>=amount_minor AND (fee_minor IS NULL OR fee_minor>=0) AND state IN ('quoting','quote_unknown','quoted','confirmed','submitting','unknown','pending','succeeded','failed','reversed','review','expired')"
OLD_CONSENT = "state NOT IN ('confirmed','submitting','unknown','pending','succeeded') OR (confirmed_at IS NOT NULL AND confirmation_id IS NOT NULL AND fee_minor IS NOT NULL AND reserved_minor=amount_minor+fee_minor)"
NEW_CONSENT = "state NOT IN ('confirmed','submitting','unknown','pending','succeeded','reversed') OR (confirmed_at IS NOT NULL AND confirmation_id IS NOT NULL AND fee_minor IS NOT NULL AND reserved_minor=amount_minor+fee_minor)"
REVERSAL = "state<>'reversed' OR (submitted_at IS NOT NULL AND paid_at IS NOT NULL AND provider_id IS NOT NULL AND record_digest IS NOT NULL AND encrypted_record IS NOT NULL AND reason='provider_reversal')"


def upgrade():
    op.drop_constraint(
        "ck_wallet_withdrawal", "buyer_wallet_withdrawals", type_="check"
    )
    op.create_check_constraint(
        "ck_wallet_withdrawal", "buyer_wallet_withdrawals", NEW_STATE
    )
    op.drop_constraint(
        "ck_wallet_withdrawal_consent", "buyer_wallet_withdrawals", type_="check"
    )
    op.create_check_constraint(
        "ck_wallet_withdrawal_consent", "buyer_wallet_withdrawals", NEW_CONSENT
    )
    op.create_check_constraint(
        "ck_wallet_withdrawal_reversal", "buyer_wallet_withdrawals", REVERSAL
    )
    op.execute(NEW_GUARD)


def downgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM buyer_wallet_withdrawals WHERE state='reversed') THEN
        RAISE EXCEPTION 'Verified withdrawal reversals prevent destructive downgrade';
      END IF;
    END $$""")
    op.execute(OLD_GUARD)
    op.drop_constraint(
        "ck_wallet_withdrawal_reversal", "buyer_wallet_withdrawals", type_="check"
    )
    op.drop_constraint(
        "ck_wallet_withdrawal_consent", "buyer_wallet_withdrawals", type_="check"
    )
    op.create_check_constraint(
        "ck_wallet_withdrawal_consent", "buyer_wallet_withdrawals", OLD_CONSENT
    )
    op.drop_constraint(
        "ck_wallet_withdrawal", "buyer_wallet_withdrawals", type_="check"
    )
    op.create_check_constraint(
        "ck_wallet_withdrawal", "buyer_wallet_withdrawals", OLD_STATE
    )
