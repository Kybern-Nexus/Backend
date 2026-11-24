# Payluk review issue 4: truthful bank-only launch eligibility

Recorded 2026-11-24. Backend baseline `dff09d9`, Frontend baseline `0de9e35`,
plus cumulative working-tree review fixes 1–4. Controlling policy:
[Merchant verification at launch](../../product/merchant-verification-launch-policy.md).

## Owner decision

The owner reported Payluk's meeting confirmation that Payluk requires bank
resolution only for merchant-customer transactions, does not require additional
KYC, and does not provide identity verification. The owner approved launching
without mandatory identity documents; business/CAC verification is later scope.
This is owner-reported confirmation, not a representation of a signed contract
or acceptance of every remaining provider/legal/launch requirement.

## Implementation

- Added explicit trusted policy `payluk_bank_resolution_v1`. It attests current
  resolved and merchant-confirmed bank details with `kyc_verified=false`.
  Other providers retain the default identity-and-bank requirement. Browser
  requests cannot choose or attest the policy.
- Python eligibility and the PostgreSQL payout insert guard enforce the same
  boundary. Generic/legacy Payluk KYC assertions cannot authorize new payouts.
  Old immutable audit facts are preserved, not rewritten as identity evidence.
- Merchant status displays bank confirmation truthfully, never an identity or
  business badge. The API reports no identity or business verification requirement
  for launch and does not mark either as verified. Bank availability, profile
  readiness and payout availability remain separate.
- Current profile, bank expiry, store ownership, merchant authority acknowledgement,
  recent sign-in/CSRF for bank changes, exact fee consent, available balance,
  revocation and financial-review holds remain effective. A status read cannot
  clear a revoked eligibility fact. No BVN/NIN/document collection was added.
- Store-scoped serialization prevents concurrent first status checks from creating
  conflicting facts. The eligibility endpoint commits its trusted assessment;
  this does not create a payment or payout.
- UI copies the existing approved verification/payout card structure and explains
  bank readiness, later business verification and applicable review holds.

## Database and validation

Migration `t03i20261124b` replaces only the eligibility clause in the payout
request guard, preserving all immutable-request and financial-transition checks.
Upgrade, empty downgrade and re-upgrade passed on isolated `backend_verify`.
Rollback refuses while new bank-policy audit evidence exists. No application
or production database was migrated.

Combined isolated PostgreSQL and mocked-provider suite:

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_bank_policy.py verification/test_payluk_payout_quotes.py verification/test_payluk_seller_bank.py verification/test_payouts.py verification/test_durable_payout_dispatch.py verification/test_payluk_payout.py verification/test_payluk_release.py verification/test_payluk_financial_reads.py verification/test_release_orchestration.py --tb=short
```

Result: **204 passed**. Additional `verification/test_payout_execution.py`
run: **12 passed**. They cover bank-only eligibility without identity claims,
legacy-fact rejection in Python and SQL, unchanged other-provider requirements,
revocation, concurrency, bank setup, fee quote/consent/execution, privacy/CSRF,
immutable evidence, downgrade refusal, exact canonical outcomes and money
reservation/recovery. No external financial operation was initiated.

The first broad run exposed obsolete bank tests and shared Redis test-loop
state. Assertions were updated to the approved bank-only policy and mandatory
fee-quote contract. Each HTTP fixture now owns/closes its Redis client on the
same event loop; rate, authentication and CSRF checks remain active in the quote
HTTP acceptance case. The final broad run above passed.

Frontend `npm run type-check`, focused ESLint and the Vinext production build
passed. Generated `next-env.d.ts` changes were restored after validation. New
core/migration/tests pass Ruff; the bank service introduces no new Ruff findings
and retains five existing findings (three unused-variable, two broad-exception).
Whitespace and tracker checks pass. Browser/live-provider acceptance is not
claimed by these build and API tests.

## Rollout and remaining review

Apply migrations through `t03i20261124b` before restarting the updated API,
worker and dispatcher. Fresh bank-policy assessments supersede legacy assertions
for current valid banks. Historical queued requests with old eligibility may
fail safely and require a new reviewed payout; no identity approval is invented.

Review issues 1–4 are addressed within their recorded scopes. Next is review
issue 5: automatic shipping's category call/response mismatch. Placeholder parcel
and contact data, deployment gates, documentation accuracy, OAuth policy and
remaining provider/lifecycle acceptance are still separate open work.
