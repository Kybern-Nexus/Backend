# Canonical pickup, parcel documents and cancellation safety

Recorded 2 December 2026. Backend base `e7dae0f`, Frontend base `e861d26`, plus
the collection/report/pickup/waybill working tree. This follows E-T02-014 and
supersedes its earlier unimplemented pickup/waybill boundaries only in the exact
scope below. No provider financial write, dashboard change, physical delivery or
production deployment occurred in this slice.

## Implemented application behavior

- Only an applied, current, authenticated canonical lookup matching the original
  booking/reference/courier/addresses/charge can start collection. Pending,
  confirmed, unknown, mismatched or superseded reads cannot do this. All current
  labels and packing must match. Unknown/incomplete plans remain pending or under
  reconciliation; this is not a general partial-shipment fulfillment protocol.
- A paid-order lock and immutable dispatched event serialize collection against
  cancellation/packing changes. Repeated pickup observations retain one event and
  notification. The event records the accepted read reference and local observed
  time; no provider pickup timestamp is invented. Standalone labels do not mutate
  paid orders. Conflicting physical/payment scope opens existing financial review.
- Original pickup evidence remains encrypted in immutable canonical reads. A later
  cancelled status cannot erase prior pickup/transit/delivery for a pre-dispatch
  refund decision. No webhook payload alone gains order or financial authority.
- Accepted canonical tracking commits before order reconciliation. Existing read
  leases, event recovery and polling permit retry after interruption without a new
  booking. This uses existing jobs/schema, not another queue or test-only service.
- Source-specific timeline/notification/UI copy distinguishes courier reports from
  seller handover acknowledgment. One reported pickup means collection started,
  not all parcels collected. Neither establishes buyer handover/acceptance or
  releases Payluk funds. Merchant/buyer detail queries retain their existing polling.
- Parcel contents come from each saved paid-plan package manifest. When a supplied
  waybill URL passes the exact configured HTTPS host policy, the merchant gets a
  private owned navigation route. No public remote URL is exposed in general order
  JSON, and no server fetch or credential forwarding occurs. Buyer/other-store and
  other-account access is rejected. Unavailable historical encryption keys produce
  a controlled 404 rather than an error or an unsafe redirect.
- Unapproved hosts, non-HTTPS links, credentials, ports, fragments, control characters
  and backslash tricks are rejected. Cancelled/failed/returned labels do not expose
  a usable waybill or authorize collection. The document CDN allowlist is server
  configuration, with a documented example-host default; no endpoint/key logic is
  rewritten between sandbox and live. Existing internal IDs remain out of UI text.
- Booked-order cancellation refunds wait for exact canonical label cancellation
  and no prior pickup. Unknown/wrong-account or unusually large retained histories
  stay under review. Buyer UI explains the hold and offers no premature fee consent.
  Amounts/fee rules and owed entitlements do not change. Cancelled status does not
  prove carrier charges were returned. Carrier cancellation execution and actual
  shipping cost reconciliation remain separate work.

## Executed verification

**249 backend checks passed**, no skips/failures:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_courier_pickup.py verification/test_courier_collection.py verification/test_shipping_packing.py verification/test_shipping_booking.py verification/test_shipping_tracking.py verification/test_fulfilment_lifecycle.py verification/test_receipt_confirmation.py verification/test_payluk_release.py verification/test_paid_cancellations.py verification/test_refund_contracts.py verification/test_order_notifications.py --tb=short
```

The new focused pickup/document suite independently passed 18 checks. After adding
controlled unreadable-key handling to the document route, its two relevant cases
were rerun and passed, including ownership, private/no-referrer redirect, absence
of an unsafe location on failure, and a rejected unapproved document host:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_courier_pickup.py -k 'waybill_is_private or unapproved_document' --tb=short
```

The real-component desktop/mobile browser suite passed **36 checks**. Two added
refund-message checks then passed separately; the same production UI code was
used, for **38 distinct browser checks**. Buyer document controls and delivery-code
verification stay absent; merchant document links/contents and source labels are
checked. Required acknowledgment and all earlier shared-control/refund assertions
remain. HTTP fixtures are explicit; no actual courier action is claimed.

```sh
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:controls
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:controls -- --grep 'courier cancellation checks'
npm run type-check
npm run lint:baseline
npm run build
npm run build:vinext
```

All passed. Application security Ruff, focused import/error checks, Compose quiet
configuration validation, diff checks, tracker and release-map validation passed.
No new migration was introduced. Earlier Payluk migrations still follow the normal
upgrade-head process. Verification uses isolated PostgreSQL/Redis, synthetic
principals/transport and existing synthetic budget-reset helpers; production
pacing and financial assertions were not weakened. Real external provider HTTP
is forbidden in these tests. No live proof or callback acceptance is inferred.

## Remaining contract/operational acceptance

- Rider/recipient OTP and proof-of-delivery API mapping, including partial final
  delivery and delegated recipients. Store-pickup codes remain separate and work.
- Actual carrier cancellation/return execution and shipping cost receipts. Current
  holds prevent premature cancellation refunds; they do not cancel physical labels.
- Correct current account/Test/Live webhook setting and a signed provider-origin
  callback. Prior missing-signature observations remain unresolved and are not
  replaced by local passing tests.
- Physical courier/waybill acceptance, live route/serviceability and prepaid funding.

The [operations clarification](../../commerce/shipbubble-delivery-operations-questions.md)
is ready for the owner and has not been sent. See the updated
[handover flow](../../commerce/courier-handover-flow.md) for current behavior and
configuration. T-02 remains in progress, not end-to-end courier launch-verified.
