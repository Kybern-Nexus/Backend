# T-01 item ledger and reconciliation

Provider-independent implementation, 2026-10-26. This is local accounting of
provider-held proceeds. It does not create a MartsPlaza wallet, establish custody,
initiate a payout or authorize fulfilment. Live provider acceptance remains deferred.

## Frozen paid facts

C-02 payment observations now call the ledger inside the same database transaction.
A failure after accounting starts rolls back receipts, stock, financial items and
journals together. Each successfully funded order freezes one financial item per
checkout line: exact selling quantity, immutable selection, agreed pre-promotion
commission basis, paid merchandise, confirmed provider fee, buyer/seller tax,
fulfilment share, commission and seller net. Unknown fees/taxes are never zero.

Commission uses the authoritative funding-time 5% or eligible waitlist waiver
already locked by C-02. Merchant promotions reduce paid merchandise, not the
commission basis. Fulfilment is apportioned by the agreed merchandise bases with
largest fractional remainder and immutable-key tie-breaking. Every kobo is
conserved. Pickup charges remain fulfilment charges; no carrier payee is inferred.

## Journal convention

Positive entries are debits; negative entries are credits. Every journal's debit
sum equals its credit sum and declared principal. Only complete sealed journals
can commit. Entry count, account whitelist, scope and numeric limits are checked
in PostgreSQL as well as the application. No entries may be appended to a sealed
journal; identity, provenance, allocations and history cannot be edited directly.

| Event | Debit | Credit |
| --- | --- | --- |
| Canonical verified funding | Provider clearing | Provider unallocated |
| Successful paid-item allocation | Provider unallocated | Seller held, commission pending, fulfilment pending, confirmed provider fees and taxes |
| Canonical verified refund | Provider unallocated | Provider clearing |
| Authorized proceeds reclassification | Source seller liability | Target seller liability |

Funding awaiting recovery is never seller proceeds. Refund-before-capture creates
an unresolved clearing position, then a matching capture offsets it; it never
creates a sale. An unexpected refund after allocation remains a payment-recovery
case: receipt accounting records the reported cash event but does not invent a
seller/commission reversal. T-05 owns authorized reversal posting and execution.
An extra physical charge has separate unallocated cash and a recovery obligation.
Unsupported currency, zero or contradictory receipts remain explicit diagnostic
exceptions rather than being rewritten as ordinary NGN sales.

Provider/charge/outcome determines cash identity; event IDs do not count a charge
twice. A sale is allocated once per charge/order. Replays of older confirmed
payments may gain ledger coverage only from persisted matching canonical receipts
and immutable confirmed financial terms, without deducting stock again. Historical
confirmed payments without financial-item coverage make the merchant read unknown,
not a fabricated zero. There is no automatic production backfill or provider call.

## Separated proceeds and authority

`ProceedsTransfer` is an internal command, never an HTTP schema for buyers or
merchants. It conserves seller proceeds across held, disputed, available and
processing buckets. T-03/T-04 must first authorize and persist the referenced
receipt, release deadline, dispute decision or payout event. Payment itself never
makes proceeds available or commission earned. Before posting availability, T-03
must also obtain authoritative partner release confirmation; a buyer receipt or
clock trigger alone is not proof that the financial partner released funds.

Command IDs and item-scoped authority facts cannot be applied twice. Transfers
lock the order before its item, matching payment coordination, then validate the
source balance and journal identity. Concurrent requests cannot overdraw a bucket.
Open payment recovery prevents new availability/processing. Replaying an existing
operation does not move money again. Journal/provider gates serialize postings
against a statement's closed recording window. The actual recording timestamp is
assigned after the posting gate, so a delayed transaction cannot backdate cash
into a completed report.

Payout KYC, bank verification, receipt-based three-day release timers, item dispute
eligibility and financial partner execution remain with their owning later tasks.
These accounting functions do not bypass those prerequisites or authorize a bank
transfer. There are no public release, journal-edit or payout shortcuts.

## Quantity and refund calculations

The ledger-backed entitlement helper uses the existing cumulative exact-quantity
arithmetic. Full refunds reverse full merchandise/commission, partial quantities
use differences between cumulative entitlements, and only seller-fault quantities
receive their proportional original-delivery share. Repeated per-request rounding
is prohibited. The basis is actual discounted merchandise paid and original locked
pre-promotion commission. Pickup-fee refundability, tax/provider fee reversals and
return shipping are not inferred from the delivery helper.

T-05 must validate permitted unit increments, lock/persist cumulative quantities,
deduplicate approved requests and post/execute the authorized reversals. A
mathematical quote alone does not initiate or authorize a refund.

## Reconciliation evidence

`TrustedStatement` is an internal verified-adapter input, explicitly complete for
its declared local cash-recording window. It contains canonical funding/refund
identities, integer amounts and currency. Provider-native settlement/custody
windows must be mapped explicitly; timestamps alone are not bank settlement.

The bounded comparison records matches, missing local operations, missing
statement operations, amount/currency discrepancies and incomplete scan coverage.
A scan exceeding 1,000 rows cannot pass. Conflicting statement replays are refused;
reports are immutable. Comparison never repairs a journal, resolves a dispute or
moves funds. A passing cash-operation comparison explicitly does not confirm
custody, settlement or the financial partner's production capabilities.

`observation_issues` separately detects unsupported/unrecorded and contradictory
C-02 cash receipts. Payment recovery remains authoritative even when a local cash
statement matches; a statement cannot silently release those holds.

## Private merchant read

`GET /api/v1/commerce/proceeds` uses the secure browser session and owned merchant
store, with private/no-store headers. It returns named store context and separate
held/disputed/available/processing amounts. Aggregate kobo amounts are decimal
strings to preserve exactness beyond JavaScript's integer limit. Missing historical
allocation coverage returns null balances. Withdrawals and verified custody remain
false while the provider/workflows are unavailable. Provider references, buyer
identifiers and raw journal provenance are not returned.

This backend read is ready for E-03's real merchant operations UI. No prototype
wallet/balance screen has been populated with fake settlement data.

PricePal now uses the store/buyer-scoped ledger purchase source. Funded candidates
require a paid allocated order and exclude open payment recovery. The source
continues returning unavailable completed-purchase history until T-02 fulfilment
and T-04 resolution coverage exist. Payment is not proof of delivery or a completed
purchase, and missing coverage is not zero past purchases.

## Operations and migration

Revision `t01a20261026a` follows `c02c20261026c`. Apply through the ordinary development
migration/startup path. Existing Compose ports are unchanged. Populated downgrade
is refused; export/reconcile first. Direct journal/item/audit mutations are guarded.
The existing deliberate parent-order cleanup convention cascades this accounting
history, as with C-02 audit. Normal short retention explicitly excludes every
order with a financial attempt; legacy/public order deletion is retired. Privileged
parent deletion is therefore an administrative purge, never routine retention.
Production retention/access/backup approvals remain separate release work.

Verification uses only isolated/disposable databases:

```sh
.venv/bin/python scripts/run_local_broker_verification.py
.venv/bin/python scripts/verify_ledger_migration.py
.venv/bin/python scripts/verify_payment_coordination_migration.py
```

See [T-01 completion evidence](../implementation/evidence/t-01-local-ledger.md).

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](../product/launch-commercial-policy.md) for the controlling rules.
