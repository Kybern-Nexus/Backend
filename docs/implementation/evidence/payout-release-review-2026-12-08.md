# Release review payout recovery — 2026-12-08

The owner supplied redacted EC2 diagnostics for two merchants with confirmed
banks and store-level release holds. The records exposed a self-blocking release
assessment and a resolved-but-held case for an already-booked release. See
[incident, deployment and recovery runbook](../../commerce/release-review-recovery.md).

Implemented an audited lookup-only Payluk recovery service, MFA/CSRF/revision-
protected admin endpoint, immutable database-linked reconciliation proof, scoped
assessment exclusion for the case being reconciled, and safe retirement of
already-booked release work. Ordinary release booking/payout paths retain their
financial holds. New escalations reopen resolved cases. Added a runtime-packaged
operator CLI, actionable merchant review notices and an Admin recheck action.

The bank eligibility response adds `bank_configured` and `review_kind`; it never
asserts identity verification. Merchant dashboard, verification and proceeds
views distinguish financial review from missing bank setup and offer support
contact/check status. User-facing references use store names, never raw IDs.

Validation in a fresh privately migrated backend_verify schema:

- Release orchestration, bank eligibility and finance-guard suite: 45 passed.
- Admin HTTP boundaries, guarded item release and payout regressions: 67 passed.
- Seller bank, Payluk release and Payluk payout suites: 171 passed.
- Final expanded release/finance/admin recovery suite: 34 passed (includes proof
  immutability, wrong-revision SQL rejection and scoped own-hold checks).
- Frontend review browser suite: 18 passed across desktop/mobile.
- Admin browser suite: 14 passed across desktop/mobile; unit permissions: 3 passed.
- Frontend TypeScript, focused ESLint and Cloudflare/Vinext production build passed.
  Admin TypeScript/Vite production build and backend configured Ruff security passed.
- New migration applied successfully from an empty private schema. CLI help and
  runtime COPY checked. No full image build or external financial write performed.

Commands and exact modified-source hashes are recorded in the tracker/source
manifest. Suites overlap; these counts are separate runs, not a unique-test total.
No EC2 data changed by this work. Deployment and provider-backed rechecks of the
actual accounts are pending; success must be observed before claiming them fixed.

## Review after upstream pull

Reviewed Backend `ee81573` and Admin `fd14808`; Frontend had no newer commits.
Preserved the upstream migration and Cloudflare pipeline. Replaced blanket manual
hold clearing with the evidence-backed recheck; merged both migration branches
into single head `a01u20261208`. The upgrade from the exact upstream branch passed
an isolated migration test. Re-ran combined release, finance, admin and bank
regressions after integration. Admin production build, unit and 14 browser tests
passed again. Fixed the deployment condition so actual `main` pushes deploy the
admin-dev Worker as declared by the trigger, with one serialized deployment group.
No deployed merchant records were modified during this review.

## Owner-reported deployment outcomes (2026-12-08)

The owner ran the deployed lookup-only recovery on EC2:

- Shea & Bloom Skincare & Beauty: `resolved`, `changed=true`, `outcome=booked`.
  This confirms that its missing native release was booked and the corresponding
  release hold resolved. A subsequent merchant payout request has not been verified.
- Kainos Gadgets: two attempts returned `review_required`, `changed=false`,
  `local_release_checks_failed`. The hold and balances were preserved. This passes
  the provider approval validation but fails a subsequent local consistency check.

The pre-2026-11-24 adapter used `payluk:release:<release reference>` operation
keys; the later cash-backed adapter uses `payluk:credit:<provider cash ID>`. That
is a plausible compatibility cause for this older account, not yet established
from the owner's records. A redacted read-only comparison was requested before
any alias handling or hold-clear change. Matching amounts alone is insufficient.

A local additive `check` field now maps known local rejection messages to bounded
operator codes without returning provider IDs, bank details or arbitrary exception
text. Seven reconciliation checks and configured Ruff security passed. This
small diagnostic change remains uncommitted pending the record comparison and
any resulting compatibility correction; no additional EC2 writes were performed.

### Legacy format confirmed and correction verified

The owner's follow-up comparison confirmed the old operation equals its frozen
release reference and its event equals the original bound escrow; the fresh
approval uses a cash-credit ID. The diagnostic change above is now included with
the tightly bound legacy-format recovery, tested in 42 integration and 63
additional provider/recovery checks. See [the superseding legacy recovery record](payluk-legacy-release-2026-12-08.md). Backend deployment through a01v20261208
and the actual Kainos recheck remain pending; no additional verification is needed.

### Both deployed release holds resolved

The owner subsequently reported Kainos `resolved`, `changed=true`,
`outcome=already_booked`, `legacy_operation_linked=true`. Shea & Bloom was
previously confirmed `resolved/booked`. Both original release-review blockers
are now resolved on the owner's deployed accounts. Post-recovery payout
eligibility/request and bank receipt remain the next acceptance checks.
