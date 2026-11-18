# C-02 / Payluk item 5 baseline — 18 November 2026

Revision under review: Backend base `af6a108`, lifecycle suite/runbook changes.
This is partial item 5 evidence, not financial lifecycle acceptance.

## Application verification

Twelve test modules selected by `scripts/run_verification.py --integration
--suite payluk-lifecycle` were run together in that order against disposable
PostgreSQL 16 (`backend_verify`) and dedicated loopback Redis DB15. The private
harness created the disposable database, migrated to `c03q20261118q`, downgraded
the empty database to `c03h20261117h` and upgraded again before pytest. Both
migration commands succeeded. Provider HTTP/email were blocked by the verification
fixtures; canonical financial responses were synthetic.

Result: **213 passed, 1 optional browser case skipped**. The initial combined run
found an obsolete session-monitoring allowlist assertion; it was missing the
existing `settlement_poll`/`ready` labels. Only those fixed non-private dimensions
were added; private-label rejection and cross-merchant isolation remain checked.
The final combined rerun passed. No runtime financial behavior changed.

Private execution log: `var/private/validation/payluk-lifecycle-20261118.log`.
It is ignored and is not a public financial evidence payload.

## Separate browser verification

The optional store-credit browser scenario was then enabled explicitly with
`MARTSPLAZA_STORE_CREDIT_BROWSER=1` and run against another fresh migrated
disposable database: **1 passed**. It used the existing built sibling Frontend,
real cookie-authenticated API calls and database state, with synthetic financial
responses. This is credit consent/checkout browser evidence, not Payluk SDK
checkout or a new production-build verification. Private browser execution log:
`var/private/validation/wallet-verify.log`.

## Actual Payluk observations

Fresh read-only staging checks using private test configuration:

- `scripts/check_payluk_staging.py`: merchant balance and customer access HTTP
  200; `read_access_verified: true`.
- `scripts/verify_payluk_customers.py` without `--create-fixtures`: existing
  synthetic buyer and seller both `verified` by the provider lookup/role checks.
  This is customer profile/role verification, not merchant financial KYC approval.
- Both commands report `payment_execution_enabled: false`.

No new customer, escrow, payment session, collection, refund, release, commission
movement or bank withdrawal was submitted. No existing financial operation was
retried. These checks do not establish funds custody or end-to-end acceptance.

## Remaining acceptance

The [lifecycle runbook](../../commerce/payluk-lifecycle-acceptance.md) lists exact
scenario boundaries. The historical standalone Test Bank collection and the
owner-reported webhook result remain separate evidence, not a freshly verified
provider-funded application order. Approved checkout browser completion with
Payluk, actual refund-wallet/bank outcomes, item holds, seller release, commission
routing and seller payout recovery still need supported contracts and correlated
provider execution. Item 3 and item 4 remain blocked/pending respectively, and
payments remain disabled.
