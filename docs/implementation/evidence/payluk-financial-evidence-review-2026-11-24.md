# Payluk review issue 2: financial completion evidence

Date: 2026-11-24. Baseline: Backend `dff09d9` plus the issue 1 and issue 2
working-tree fixes. This records implementation verification, not live bank
receipt or acceptance of all MartsPlaza commercial policies by Payluk.

## Contract and sources

The owner authorized the second review fix after discussing its effects on
processing/available proceeds and withdrawal completion. Official sources read:

- https://docs.payluk.ng/api-reference/disputes/buyer-confirm-payment-standard
- https://docs.payluk.ng/api-reference/payments/get-payment-history
- https://docs.payluk.ng/api-reference/payments/verify-payment
- https://docs.payluk.ng/concepts/fees-and-settlement

The confirmation endpoint releases the entire standard escrow. Payment verify
executes an intent; it is not a status query. Customer history provides the
transaction type, direction, amount, fee, status, bank/escrow details and times.
The documented seller escrow credit has a separately generated reference and a
zero transaction fee; the original escrow fee remains on the escrow/details.

At the owner's request, the MIT-licensed Payluk API skill version 1.0.2 was
installed at `.agents/skills/payluk-api`, upstream revision
`85f7828a626914a9799629e6c0e113f6ee5e867f`. Its source and known documentation
drift are recorded in `INSTALLATION.md`. No helper script or credential-dependent
API command was run. The skill's examples do not override current contracts.

## Release implementation

The adapter loads the persisted submitted intent, original sealed Payluk
binding and item from its original payment attempt. Plain values cross the
session boundary. A whole-escrow confirmation is permitted only for a single
ledger item, its complete original quantity and its complete original seller
entitlement. Inconsistent local/escrow fee arithmetic stops before the write.

After confirmation, and during lookup, the same customer-scoped reads verify:

- Exact escrow identity/token, original amounts/fee/delivery, actor scope and
  `COMPLETED` / `CLOSED` state. Refunded, split or seller-claimed states alone
  cannot establish the required completion.
- A unique seller credit found by escrow token in date-filtered customer
  history, independently of the buyer payment reference. Reads use the shared
  bounded transport; oversized, duplicate or missing histories cannot approve.
- Successful NGN escrow credit, exact seller amount, zero credit transaction
  fee, matching identities/environment when supplied, and valid transaction
  time. Embedded original amounts/fees must match when supplied.

Only then is a `TrustedRelease` issued. Its operation/event identity and
observation time come from the provider credit, so repeated observations remain
stable and the same cash cannot masquerade as a new local release operation.
Pending reads have distinct observation identities to avoid false event
conflicts during normal polling.

## Withdrawal implementation

Initial submission retains the fenced create-intent/execute protocol, followed
by a canonical customer-scoped transaction read. An execution acknowledgement
cannot complete the payout. Both submission and lookup validate exact reference,
type/direction, bank details, amount, fee, currency, customer scope, optional
merchant/environment fields, operation identity and transaction time. Actual
amount plus fee must equal the reserved gross. Recovery remains read-only.

Failed/reversed status no longer invents `returned_minor`. Without confirmed
returned cash, existing restoration/reconciliation logic keeps funds reserved
or raises a review case rather than recreating spendable proceeds.

## User-visible behavior and boundaries

Receipt confirmation still records receipt; payouts still use the same screens.
Money becomes available/completed only after matching evidence is read. Missing
or inconsistent evidence remains processing/unknown, retains funds and uses
the existing bounded recovery/review mechanism. No manual staff assertion can
replace the provider receipt.

Previously accepted orders can reveal fee/net inconsistencies under these
checks. They require reconciliation; this change neither rewrites their terms
nor automatically repairs balances. Partial standard-escrow releases remain
unsupported and do not submit a whole-escrow release. Dynamic seller payout
fees and financial KYC authority remain review issues 3 and 4, respectively.

## Validation

Combined adapter/evidence, seller-settlement, isolated PostgreSQL submission
fence, durable payout dispatch and release orchestration suite:

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_payout.py verification/test_payluk_release.py verification/test_payluk_financial_reads.py verification/test_payluk_seller_settlement.py verification/test_payout_execution.py::test_timeout_keeps_processing_then_lookup_succeeds_without_resubmit verification/test_payout_execution.py::test_crash_after_claim_and_empty_lookup_never_repeats_submission verification/test_durable_payout_dispatch.py verification/test_release_orchestration.py --tb=short
```

Result: **148 passed**. Final adapter/read recheck after the last validation
changes: **96 passed** (a subset, not 96 additional distinct checks). Changed
adapter/validator/test Ruff checks and whitespace validation pass. Shared
transport tests use HTTPX MockTransport; all external provider calls are blocked
by the verification fixtures. No real checkout, release, withdrawal or provider
balance was modified. Broader unrelated API-test failures from the initial
repository review are not claimed resolved here.

Review issues 1 and 2 are fixed and validated within this scope. Next: issue 3,
the seller payout endpoint's assumed zero fee. Remaining KYC, shipping,
deployment-gate, documentation and OAuth-policy review work stays open.
