# Seller-funded original-fee cash refund evidence

Recorded 26 November 2026. Backend base `9566557` and Frontend base `50f4239`,
plus the refund-funding working tree. This is scoped local acceptance within
fixed checklist item 2. It is not a deployment, actual Payluk transfer receipt,
bank settlement, launch gate or completion of all refunds.

## Implemented scope

An approved protected original-escrow refund may leave its retained processing
fee owed. The original merchant can prepare an actual wallet-transfer fee quote,
review and explicitly confirm amount plus fee, and reserve eligible released
proceeds from that seller's other paid orders in the same store. The original
buyer is resolved server-side; no browser-selected customer or arbitrary amount
can authorize a transfer. Existing accepted credit excludes cash funding.

The worker commits create/execute fences, resolves uncertain acknowledgements by
reads only, and requires independently matched canonical sender debit and buyer
credit before buyer availability or quantity settlement. Frozen original refund
receipts remain unchanged. Balanced journals reserve/consume the source proceeds,
record compensation and settle the approved shortfall once. Original provider
payment fees remain non-refundable, borne by the seller for this protected scope.

A matching zero-fee failure without earlier success returns the reservation;
charged-fee failure, contradictory evidence, missing buyer credit or changed
beneficiary stays held for reconciliation. Successful transfers have configurable
read-only follow-up. A later changed outcome holds affected buyer cash, prevents
new spending of a deficit and blocks seller payouts, without deleting earlier
receipts or sending another refund.

The real merchant component consumes the new API with exact fee display and the
shared confirmation dialog. The buyer wallet shows a reconciliation hold. UI
references use public order/refund references; private customer IDs/phone/name
stay in encrypted backend observations. Browser assertions do not equate a
successful confirmation response with buyer cash receipt.

## Verification environment and boundaries

- Dedicated PostgreSQL `backend_verify` and isolated Redis; no production or
  developer application database migration/data mutation.
- Real SQLAlchemy transactions, database guards, original order/payment/refund
  fixtures, ledger accounting and concurrent sessions. External provider calls
  are synthetic and actual provider network calls are blocked in verification.
- Cookie/CSRF HTTP checks use the real FastAPI route and PostgreSQL, with the
  rate limiter replaced for deterministic testing. The browser component uses
  explicit HTTP fixtures, not real Payluk transfers.
- Both production bundles build; the same configured provider adapter serves
  test/live credentials and endpoints. No real financial write or deployment was
  performed to claim this acceptance.

## Validation

Final financial regression: **286 passed, 1 existing opt-in browser skipped**.
Final canonical/action-copy contracts: **20 passed**. Desktop/mobile shared
controls and refund component checks: **22 passed**. Type checking, clean lint,
Next.js build, Vinext/Cloudflare build and application security Ruff checks passed.
Empty migration rollback/upgrade and populated rollback refusal passed.
Exact commands are recorded in E-C02-040 of the tracker. The combined
suite covers refund funding, strict canonical contracts, existing buyer-wallet
flows, seller payouts, durable dispatch, store credit and voluntary refund fees.
One existing opt-in full browser/store-credit test is excluded by its existing
flag; the shared-controls browser suite independently executes 22 desktop/mobile
checks, including six new refund-funding cases.

The focused tests include lost intent/execute acknowledgements, exact fee consent,
sender success without buyer credit, conflicting or wrong-amount receipts,
cash/credit acceptance races, gross source reservations, immutable consent,
zero-fee failure recovery, ambiguous failure holds, later reversal holds and
read-only follow-up, expired review preservation, original seller authorization,
private HTTP responses, CSRF and strict acknowledgement. A populated rollback is
rejected; empty migration round-trip is checked separately.

The broader run initially exposed an incorrect expected HTTP 404 instead of the
existing merchant-only 403 contract, and synthetic refund wakeups crowding the
bounded deadline-promoter batch in later payout tests. The new fixture now retires
its own scheduled wakeups. Payout timeout/recovery assertions are unchanged; no
production behavior was weakened to satisfy a test.

## Still open

[The fixed checklist](../../commerce/payluk-completion-checklist.md) remains the
source of scope. Original-fee cash supplements are implemented with local evidence;
actual provider sender/recipient receipts, failure outcomes and complete lifecycle
acceptance remain item 5. Post-release refund funding and retained collected
commission at seller cost remain item 2. The adopted 24-hour request/notice path,
item isolation and actual waiver/commission cash routing remain item 3. Rate-plan
detail is an operational follow-up, not a new blanket provider blocker.
