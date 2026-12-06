# T-02 fulfilment, deadline decisions and verified handover

Current delivery/receipt/release rules: [6 December amendment](carrier-delivery-receipt-policy.md).
The three-day Payluk release clock and delivery-code requirement below are superseded.

Provider-independent implementation, 2026-10-27. Live GIGL and financial execution
remain explicitly deferred; T-02 is not represented as fully launch-verified.

## Paid scope and merchant operation

Payment observation creates one fulfilment in the same transaction as confirmed
stock consumption and sealed financial allocation. Unpaid, uncertain or recovery
payments cannot authorize fulfilment. Every item links to its immutable paid
ledger item and exact quantity. Failure rolls back the whole payment transaction.

The original preparation/dispatch deadline is frozen from confirmed funding time
and checkout promises (one to seven elapsed days); settings and callback replay
cannot change it. Merchant queue/detail are store-owned. Packing requires explicit
selection and packing checks. Delivery dispatch requires actual carrier handover;
carrier name/reference remain seller-reported, never provider verification.

## Readiness, collection and explicit decisions

A packed pickup order can be marked ready within its effective preparation
promise. This persists a durable notice in the buyer-owned order timeline. Merely
opening an order is read-only. The buyer explicitly acknowledges the displayed
notice; only that evidence starts seven elapsed days for collection. The order
shows its collection deadline and a prominent in-app reminder during the final
48 hours. Readiness alone never claims the buyer was notified.

After a missed preparation promise the buyer may request cancellation/refund or
accept/decline a merchant-proposed new date. After collection expiry the merchant
may request cancellation/refund or propose an extension for buyer agreement.
Proposals must be future dates within seven days of proposal; pending/declined/
expired proposals do not change a deadline. Accepted dates are separate immutable
events: the original promise remains visible. Expired proposals can be replaced.

Cancellation closes fulfilment actions and durably records a refund-execution
request. It does **not** claim the provider returned money, alter the paid ledger,
or restore stock without the T-05 reconciliation/eligibility path. External
execution remains pending and visible. No collection means no release.

## Buyer-held physical handover proof

Only the owning buyer can request an eight-digit code after notified pickup
readiness or actual recorded delivery dispatch. Codes expire after 15 minutes;
rotation is limited to once per minute, invalidates the previous code and does
not reset the verification budget. Codes are shown once in the private response,
never stored in plaintext, cached in a shared mutation cache, sent to PricePal,
placed in a URL, or included in normal order/merchant responses or audit text.
Storage uses an order-bound keyed SHA-256 digest. Losing the issue response
requires a new code; replay deliberately never re-echoes the secret.

The owning merchant enters the buyer-provided code at physical handover. Five
invalid attempts lock verification for 15 minutes; failed budgets commit even
when HTTP returns an error. Order locking serializes rotation/verification,
recovery, cancellation and competing actions. New actions check current scope,
revision and both preparation/lifecycle timestamps. Replay is fingerprinted.

Successful verification records exact immutable paid item links, consumes the
code and establishes physical receipt. It starts the three-day confirmation
review window from verified handover, not ETA or merchant dispatch. It does not
accept quality, suppress a dispute, complete an order, recognize earned fees or
release money. T-03/T-04 own those checks and financial authority.

## Owned HTTP and approved screens

All paths below use prefix `/api/v1/commerce/fulfilments`; all mutations require
current cookie authentication, origin/CSRF and private/no-store responses.

- `GET /merchant` and `GET /merchant/{order_id}`: owned queue/detail.
- `POST /merchant/{order_id}/pack`, `/dispatch`: strict stage/revision acknowledgments.
- `POST /merchant/{order_id}/ready`, `/extension`, `/cancel`, `/handover`.
- `POST /buyer/{order_id}/notice`, `/extension`, `/cancel`, `/code`.

Lifecycle commands use a UUID nonce and `expected_revision` matching
`tracking.lifecycle_revision`; packing/dispatch use `tracking.revision`. Unknown
fields, store overrides, status/release claims and non-strict consent reject.
Buyer reads remain `/api/v1/commerce/orders/{order_id}`. Meaningful names and
public MP order references are displayed; database identifiers remain internal.

The approved buyer-order and merchant-fulfilment layouts consume these APIs.
Actions derive from current server permissions, not synthetic UI state. Private
code visibility is hidden on expiry, navigation/backgrounding and handover.
Shipping data is exposed only to the owned merchant for fulfilment purposes.

## Deferred acceptance and owning modules

- **DEC-03 / GIGL:** real Akure serviceability, verified quotes, booking, carrier
  funding and authenticated provider evidence await the user's provider setup.
  No invented tariff, carrier success or public synthetic payment bypass exists.
- **DEC-06 partial handover:** the current proof covers all paid items in the
  store order and records every exact item link. Separate partial shipments or
  collection codes/windows are not enabled pending that policy. Item-level
  disputes/refunds remain separate and are not prevented by whole-order handover.
- **E-05 notifications:** external push/email delivery receipts, background
  reminders/retries and support escalation for readiness never acknowledged.
  Until evidenced delivery exists, the clock intentionally waits for the buyer's
  in-app acknowledgment; no claim of completed push delivery is made.
- **T-05 refunds/stock:** execute and reconcile the durable cancellation request,
  actual provider refunds and eligible stock restoration. No fake refund success.
- **T-03/T-04:** confirmation timers, item holds/disputes and eventual financial
  release. Verified handover alone cannot move funds.

These dependencies remain visible in the tracker and do not satisfy full T-02
launch acceptance. Independent local lifecycle paths are implemented and tested.

## Data and operations

`t02a20261026a` creates frozen fulfilment scope, item links and stage guards.
`t02b20261027b` creates immutable sequenced lifecycle evidence and private code
budgets. Populated downgrade refuses rather than discarding operational history.
Administrative parent-order cleanup retains the existing deliberate cascade
convention; normal application routes cannot delete evidence.

Telemetry uses bounded `fulfilment.record`, `fulfilment.advance` and
`fulfilment.lifecycle` names without secret/body/entity labels. Synthetic browser
funding exists only in an excluded verification CLI restricted to `backend_verify`;
no live payment, bank or carrier is contacted. Development Compose ports and
private env files are unchanged. See the implementation evidence report.
