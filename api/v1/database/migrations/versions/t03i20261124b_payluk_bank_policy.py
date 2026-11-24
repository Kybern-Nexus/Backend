"""Explicit bank-only Payluk eligibility, without fabricating financial KYC."""

from alembic import op

revision = "t03i20261124b"
down_revision = "t03h20261124a"
branch_labels = None
depends_on = None

# Preserve all prior immutable-request and financial state-transition guards.
OLD_GUARD = """CREATE OR REPLACE FUNCTION guard_payout_request() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.state<>'requested' OR NEW.reconciliation_required OR NEW.submitted_at IS NOT NULL OR NOT EXISTS(
          SELECT 1 FROM commerce_payout_eligibility e WHERE e.id=NEW.eligibility_id AND e.store_id=NEW.store_id AND e.provider=NEW.provider
          AND e.beneficiary_token=NEW.beneficiary_token AND e.observed_at<=NEW.created_at AND e.expires_at>NEW.created_at
          AND e.facts->>'kyc_verified'='true' AND e.facts->>'bank_verified'='true' AND e.facts->>'revoked'='false')
          THEN RAISE EXCEPTION 'Verified payout request required'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','reconciliation_required','restored_at','returned_minor'])
          IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','reconciliation_required','restored_at','returned_minor'])
          OR ((to_jsonb(OLD)->>'returned_minor') IS NOT NULL AND (to_jsonb(OLD)->'returned_minor') IS DISTINCT FROM (to_jsonb(NEW)->'returned_minor'))
          OR (OLD.reconciliation_required AND NOT NEW.reconciliation_required)
          OR (OLD.external_operation_id IS NOT NULL AND OLD.external_operation_id IS DISTINCT FROM NEW.external_operation_id)
          OR (OLD.submitted_at IS NOT NULL AND OLD.submitted_at IS DISTINCT FROM NEW.submitted_at)
          OR (OLD.restored_at IS NOT NULL AND OLD.restored_at IS DISTINCT FROM NEW.restored_at)
          OR (OLD.last_observed_at IS NOT NULL AND (NEW.last_observed_at IS NULL OR NEW.last_observed_at<OLD.last_observed_at))
          OR NOT (OLD.state=NEW.state OR
            (OLD.state='requested' AND NEW.state IN ('submitting','failed')) OR
            (OLD.state IN ('submitting','unknown','pending') AND NEW.state IN ('unknown','pending','succeeded','failed')) OR
            (OLD.state='succeeded' AND NEW.state='reversed')) THEN RAISE EXCEPTION 'Invalid payout mutation'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql"""
BANK_POLICY = """((e.provider='payluk' AND e.facts->>'eligibility_policy'='payluk_bank_resolution_v1'
            AND e.facts->>'kyc_verified'='false') OR
           (e.provider<>'payluk' AND COALESCE(e.facts->>'eligibility_policy','identity_and_bank_v1')='identity_and_bank_v1'
            AND e.facts->>'kyc_verified'='true'))"""


def upgrade():
    op.execute(OLD_GUARD.replace("e.facts->>'kyc_verified'='true'", BANK_POLICY))


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_payout_eligibility
      WHERE facts->>'eligibility_policy'='payluk_bank_resolution_v1') THEN
      RAISE EXCEPTION 'Reconcile bank-only payout policy evidence before rollback';
      END IF; END $$""")
    op.execute(OLD_GUARD)
