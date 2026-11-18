# C-02 stock and payment coordination

Implemented locally on 2026-10-26. Live Payluk activation, verified provider
capabilities and signed sandbox acceptance remain explicitly user-deferred.
This document supersedes the earlier reservation-only foundation scope.

## Buyer and merchant behavior

Payment secures stock by default. Creating a review, unpaid order or payment
attempt does not hold stock under that policy. Merchants may instead choose an
agreement reservation (30 minutes by default). Explicit acceptance atomically
creates exactly one hold for the immutable accepted quantity. A replay never
extends or revives it. Only its buyer can use that held capacity in checkout.
Cancellation and unpaid expiry release the bound holds; authoritative payment
consumes them. Other buyers and merchant stock adjustments cannot take held stock.

Price validity and stock reservation have separate clocks. An all-agreement
order preserves the earliest original agreement deadline, capped by any promotion
end, instead of inheriting the short review-submission window. After a reservation
expires, a still-valid accepted price can be paid only if stock remains available.
Listed/mixed orders retain their short review price deadline; their displayed
reservation deadline is capped by the order deadline. Cancelling/expiring an order
terminates that checkout; an agreement cannot fund a second order. A new deal is
needed after cancelling an agreement-bound checkout. No replay recreates stock.

The dispatcher sweeps expired holds and unpaid orders, and marks overdue payment
attempts uncertain. Persisted deadlines survive restart. Reservation batches and
intervals are configurable; locks follow product, variant, reservation order.

## Internal financial boundary

`TrustedCheckoutQuote` is an internal adapter contract, never an HTTP request
schema. It requires explicit per-item provider fees and buyer/seller tax amounts,
including confirmed zero values. Unknown charges are not zero. The local supported
protocol is `capture_then_allocate_or_recover`; it is an engineering contract,
not a claim that Payluk has validated it. The adapter must verify that capability
before activation. Quote totals include confirmed buyer tax; seller deductions
must cover commission, provider charges and seller tax. Authoritative funding time
locks the 5% pre-promotion commission or eligible waitlist waiver.

`TrustedObservation` is likewise internal and requires canonical, signature-
verified provider evidence before any real adapter may call it. There is no public
success/webhook bypass. `POST /orders/{id}/payment` remains authenticated,
CSRF-protected and unavailable (503; no charge initiated). Legacy order mutation
routes return 410 so they cannot bypass this protocol. Historical owned reads
remain available.

## Durable state and recovery

| Event | Result |
| --- | --- |
| Create trusted attempt | Order payment_pending; default policy still has no stock hold. |
| Timeout or crash beyond deadline | Attempt unknown; durable reconciliation marker; no blind retry/cancellation. |
| Verified failure | Failed attempt; order may be retried if still valid; no allocation. |
| Verified funding, valid stock | Atomic allocation once, owned hold consumed, order paid. |
| Funding with no stock, invalid selection, late funding or fee shortfall | Refund obligation persisted; no fulfilment. |
| Wrong amount/currency or contradictory evidence | Manual-review obligation; no allocation. |
| Duplicate event or charge | Fingerprint/event and charge deduplication prevent repeated allocation. |
| Additional distinct charge | Separate recovery obligation; original allocation unchanged. |
| Matching verified recovery refund | Obligation resolved, refunded state recorded. |
| Refund before capture | Held for reconciliation; matching capture never allocates goods. |

A provider/charge transaction lock also prevents one physical charge being used
against competing references. Current physical stock is locked and checked at
confirmation. Delayed callbacks can honor funding within the sealed quote window,
but never oversell; unavailable stock requires recovery. Transaction failure rolls
back the receipt, counters, history and allocation together.

Payment attempts, receipts, allocations and original recovery obligations have
immutable audit fields and database guards. Financial attempts are excluded from
the short unpaid-order retention sweep. This is coordination, not the T-01 ledger,
a wallet, a payout system or fulfilment authorization. Those modules retain their
own acceptance gates. No platform/provider custody is inferred from local paid
state; T-02 now derives `fulfilment_authorized` from guarded merchant preparation/dispatch
actions. It does not authorize verified handover or financial release.

## Remaining external acceptance

Confirm Payluk's actual capture/release/refund protocol, canonical charge/event
identities, signature verification, reconciliation API, fee and tax allocations,
partial/item-level recovery and custody responsibilities. Implement the real
adapter and obtain signed sandbox evidence, including failures and concurrent
last-unit payments, before enabling initiation or callbacks. GIGL activation is
also deferred. Local synthetic evidence is not provider acceptance.

See [completion evidence](../implementation/evidence/c-02-local-completion.md)
and the implementation tracker for exact verification and acceptance boundaries.

## Local verification

Apply migrations through the development startup path, using your existing Compose
ports and local credentials. Sign in as a merchant, choose agreement reservation
in selling preferences and publish available stock. As a buyer, negotiate, request
the summary and explicitly accept: the deal must show an actual reservation
expiry. Add the accepted quantity to the cart, choose confirmed pickup/delivery,
review and submit an unpaid order. Its named reservation must match the server.
Cancel: held capacity returns once. Replaying acceptance must not recreate it.
With payment policy, acceptance and unpaid checkout must never reserve stock.

Automated checks use only disposable/isolated databases:

```sh
.venv/bin/python scripts/run_local_broker_verification.py
.venv/bin/python scripts/verify_stock_reservation_migration.py
.venv/bin/python scripts/verify_payment_coordination_migration.py
```

From Frontend, the real local browser suite uses
`MARTSPLAZA_BROWSER_INTEGRATION=1 npm run test:e2e`; build the frontend first.
Never point synthetic verification at real merchant data or provider credentials.

## T-01 accounting follow-up

T-01 now records immutable cash and item-accounting journals from verified C-02
observations in the same transaction. See [ledger and reconciliation](ledger-and-reconciliation.md).
Stock coordination still does not itself grant release, custody or fulfilment
authority; the live provider and later workflow gates remain.

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](../product/launch-commercial-policy.md) for the controlling rules.
