# Issue 6 completion and actual-provider acceptance

Recorded 25 November 2026. This supersedes the remaining-repacking limitation in
[E-T02-008](shipping-packing-checkout-review.md). It does **not** certify launch
readiness or claim receipt of a Shipbubble-origin callback that was not observed.

## Completed implementation

- Checkout freezes the reusable packing rules, contact/address details, agreed
  prices and exact base-unit conversions with each selection (packing format 2).
- After a pre-booking partial cancellation, the server automatically rebuilds only
  the remaining quantities from those frozen rules. Current merchant edits cannot
  change the paid parcel measurements or unit conversions.
- Each changed paid scope has distinct deterministic parcel identities. A stale
  prepared parcel cannot be submitted after quantities change. A retry returns
  the existing shipment instead of buying another label.
- Delivery spending is capped by the remaining items' proportional delivery shares
  and unencumbered ledger funding. Cancelled/refunded shares and reserved refund
  money cannot fund new shipments. The buyer's original bill is not increased.
- Replacement services must satisfy the original measurable transit bound. The
  server chooses weighted affordable services while reserving minimum funding for
  every remaining parcel. A suitable alternative can be selected without a buyer
  courier list or another acceptance prompt. No feasible option means internal
  financial review, not a buyer surcharge.
- Entirely cancelled orders, unresolved seller waits, stale packing, unverified
  payment and ambiguous existing bookings remain blocked. A quantity change after
  labels already exist requires carrier cancellation/reconciliation; another set
  of physical shipments is never silently created.

## Canonical lookup correction

The actual sandbox creation returned complete wallet receipts matching the quoted
amounts. Shipment-list responses returned an optional `payment.shipping_fee`
summary, without payment type/status, which differed from the original charge.
That summary is not a replacement wallet receipt. The official
[shipment-list contract](https://docs.shipbubble.com/api-reference/tracking/get-multiple-specific-shipments)
does not establish one.

The common adapter now identifies complete financial receipts explicitly. A
lookup without a wallet receipt can verify the same shipment only when an
independently matching original creation receipt already exists, and reference,
courier and addresses still match. The original verified debit is retained.
Complete contradictory charges, wrong currency, card payments, failed payments
and missing/unverified creation receipts still require review. This is shared
sandbox/live logic, not a test-key exception. Earlier discrepancy evidence is
retained as history; its incorrect comparison is resolved by this contract fix.

## Local acceptance

The extended commerce/shipping suite passed **273 tests**, with the browser case
skipped in that run and executed separately. The command covers packing,
preparation, booking, tracking, checkout/orders, payments/stock, cancellations,
remaining fulfilment scope, refund contracts and deadline refund sources:

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -rs -p no:cacheprovider verification/test_shipping_packing.py verification/test_shipping_preparation.py verification/test_shipping_booking.py verification/test_shipbubble_order_bridge.py verification/test_shipping_tracking.py verification/test_fulfilment.py verification/test_order_fulfilment.py verification/test_shipbubble_checkout_rates.py verification/test_marketplace_cart.py verification/test_checkout_orders.py verification/test_payment_stock_coordination.py verification/test_paid_cancellations.py verification/test_local_coverage_scope.py verification/test_refund_contracts.py verification/test_deadline_refund_sources.py --tb=short
```

The production-built Next browser journey passed separately: **1 passed**. It
saves and reloads merchant profiles, quotes a real cart/address into an unpaid
order, checks the separate delivery charge and total, and crosses the payment
window to confirm the order page updates its deadline display. Provider I/O is
synthetic in this repeatable browser check. See the earlier evidence for viewport
artifacts and the migration downgrade/upgrade check.

A first expanded run exposed acceptance-tool data contaminating the regression
DB's global financial counts. Actual-provider data was preserved in its own
`backend_shipbubble_acceptance` database and removed only for that scenario from
`backend_verify`. The original financial assertions were not weakened; their
focused rerun passed **53 tests**, and the complete rerun above passed.

Shipping operations are also registered in the finite trace/metric vocabulary;
private arguments are not exported. Focused telemetry canaries verify both export
and bounded labels. The telemetry/diagnostic suite passed 26 tests. TypeScript, focused frontend lint,
Next and Vinext production builds also passed, recorded in E-T02-009.

## Actual Shipbubble sandbox acceptance

These checks use the real configured Shipbubble sandbox account and the same
application quote, booking, durable fence and canonical-read services. Local
payment evidence is synthetic and isolated: **no Payluk transaction, real money,
wallet funding or real courier dispatch was initiated**. Sandbox quotes are not
production tariffs or proof of nationwide live courier availability.

| Scenario | Actual result |
| --- | --- |
| Account discovery | Courier and wallet reads HTTP 200; three sandbox couriers |
| Full order | Two quoted parcels, ₦873.80 total; two bookings at ₦436.90 each |
| Canonical recovery | Both full-order bookings verified with the original receipts retained |
| Partial cancellation | Fresh two-parcel quote ₦1,373.80; half the selection cancelled and repacked automatically |
| Remaining shipment | One actual label at ₦686.90, within its remaining ₦686.90 delivery allocation |
| Partial recovery/replay | Canonical lookup verified; replay retained one booking without another label |

The guarded, repeatable diagnostic lives in
`verification/shipbubble_acceptance.py`. It accepts sandbox keys only, uses a
separate local database, retains its command/session fences and writes private
artifacts beneath `var/private/shipbubble/issue6/`. The API key, encryption material,
addresses, raw responses and provider references are never committed or printed
in its public report. This diagnostic is not part of the runtime Docker image.

## Provider-origin callback: not yet accepted

The owner confirmed the saved Test Webhook URL:
`https://api-dev.martsplaza.com/api/v1/integrations/shipbubble/webhook`.
The public endpoint rejects an unsigned notification with HTTP 401. One locally
constructed diagnostic, signed with the configured sandbox key, returned
HTTP 200 and `received: true`.

Shipbubble's documented simulator reported HTTP 200 / `Webhook sent successfully`
for both parcels. That is a provider acknowledgement, **not** proof that the
receiver persisted a provider-origin request. The owner's final all-time EC2
query returned:

```json
{"server_utc":"2026-11-25T11:54:22.720088+00:00","intakes":[{"state":"unmatched","count":1,"latest_received_at":"2026-11-25 09:21:06.303041+00:00"}]}
```

The single record corresponds to the constructed diagnostic. Unmatched is correct:
the shipment belongs to the separate acceptance database, and notification intake
must not silently adopt someone else's shipment into an EC2 store. No separate
provider-origin receipt has been established. The earlier 30-minute query became
empty because that diagnostic aged out; no records were erased.

API access-log timestamps/statuses are requested to distinguish no incoming
request from a rejected provider signature/payload. The remaining provider
questions are:

1. Does the sandbox simulator actually perform the outgoing HTTP request, and
   what target URL and delivery status/error did it observe for these attempts?
2. Is the saved **Test** webhook configuration attached to the account owning the
   supplied sandbox key, and is the callback signed with that same key using the
   documented `x-ship-signature` / HMAC-SHA512 contract?
3. Can Shipbubble supply its outbound request timestamp and response status (and
   a private sample if the receiver rejected it)? No API key should be emailed.

The deployed schema did not yet expose the new shipping-settings route when
checked; these source updates must be deployed before testing the new merchant
packing UI there. T-02 remains **implemented**, not launch-verified. The issue 6
implementation gap is closed; actual provider-origin callback acceptance remains
an explicitly unpassed integration check, not an invented success.
