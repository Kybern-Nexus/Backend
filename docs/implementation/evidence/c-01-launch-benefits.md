# C-01 local launch-benefit records and dashboard — 2026-10-26

## Scope and authority

Provider verification is explicitly deferred by the product owner. This slice
implements local waitlist provenance, one-time merchant activation and private
benefit status; it does not enable payable checkout, escrow, shipping or billing.
Approved policy/technical boundaries and operator steps are in
`../../commerce/merchant-launch-benefits.md`.

The dashboard uses existing approved merchant notice styling from the repository
handover (`merchant-dashboard.js/css`, source
`ab5923a176a330c1ee046b9f8a39c5c6b35e8c15`). It consumes actual own-account API
state and never invents a merchant benefit, wallet balance or financial success.

A protected trusted-source import has dry-run/apply modes, immutable provenance,
email normalization and no public writer. One-time activation is recorded within
validated catalog/store transactions. Concurrent first publications serialize on
the merchant key; reopen/replacement cannot renew the period. Existing activation
history is unknown until reviewed, and late imports do not silently backdate a
benefit. Read endpoints cannot start a clock. Source records are private and no
real waitlist data was imported.

## Verification

Final counts and exact source hashes are recorded in E-C01-012. The full backend
suite covers cookie access, no public writer, private responses, trusted import,
concurrent activation, one-time dates, eligibility failures and exact expiry.
Browser tests import only a synthetic waitlist entry before real publication,
check the API becomes active and consume it on the real merchant dashboard.

Disposable migration verification covers fresh upgrade, empty rollback/re-upgrade,
unknown preexisting history and refusal to discard waitlist/activation facts.
Checkout/discovery historical migration checks now target their compatible
pre-benefit schema head, so unrelated new historical markers do not mask their
own rollback guards. The checkout script also resolves its own repository path.

## Remaining work

C-01 remains in progress. Authoritative promotion/fee/order snapshots, payment-time
commission locking, final order creation and data retention/cleanup remain local
work. Waitlist history reconciliation requires actual trusted source evidence.
External fee/custody/partial release/refund and Akure pickup contracts are deferred
provider integrations, not completed capabilities. No main application deployment
or source push is claimed by isolated verification.

## Final results

- Full backend/broker integration: **547 passed** (68.94 seconds).
- Final benefit/HTTP/operator import checks: **9 passed** (4.69 seconds); the
  operator import test was added after the full run, with no subsequent changes
  to the public benefit service or UI.
- Full real-service browser suite: **25 passed** (2.6 minutes).
- Production build/TypeScript passed; lint baseline unchanged at four existing
  errors and one warning. No new application lint allowances.
- Benefit, checkout and discovery disposable migration checks passed. Single
  schema head: `c01d20261026d`. Only isolated/disposable test databases were migrated.
- Changed-code Ruff F, whitespace, reviewed-source and credential-pattern checks
  passed. Environment files stay ignored; user-customized Compose ports unchanged.
- Changes remain uncommitted/unpushed; restored existing images are not a new
  deployment. Only the main agent worked on this slice; no sub-agents were created.
