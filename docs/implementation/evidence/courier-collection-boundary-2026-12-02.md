# Courier booking versus physical collection

Recorded 2 December 2026. Backend base `e7dae0f`, Frontend base `e861d26`, plus
working tree. This extends the owner's accepted handover review; it does not
claim complete courier delivery, physical proof or a deployed change.

## Implemented

- Merchant `/ship` only books the current paid parcel plan. It leaves the order
  packed and creates no dispatched/handover/receipt event or financial release.
- Seller-reported actual collection is a separate explicit `/dispatch` action.
  All current expected parcel identities must have known valid original store,
  owner, provider/account and paid-root bindings. Review/uncertain, partial,
  changed-quantity and other-account plans cannot authorize it.
- Courier/tracking metadata comes from stored parcel evidence. Merchant text
  cannot substitute a different courier or tracking code. Confirmation replays
  preserve one event and its immutable metadata even if later tracking changes.
- Order views expose per-parcel booking/provider progress separately from seller
  collection. The view does not turn a carrier status into buyer receipt, quality
  acceptance or Payluk authority. Existing `dispatched` storage retains its
  seller-reported physical-collection meaning; no migration is introduced.
- Delivery code issuance and merchant doorstep-code verification are rejected.
  UI pickup-code forms are also hidden for delivery despite stale action flags.
  Existing pickup codes and receipt/release behavior pass regression checks.
- The actual merchant components use distinct booking and collection buttons,
  with the native required physical-handover acknowledgment. Existing approved
  card/form/timeline patterns are reused; public names/parcel numbers replace IDs.

## Verification

**166 backend checks passed**, no skips/failures, including the seven new real-DB
workflow cases. These verify booking/replay without dispatch, complete-parcel
collection binding, metadata substitution prevention, exact replay, uncertain
booking fences, buyer/seller delivery-code denial, explicit consent/ownership,
changed paid quantities and provider-scope isolation, plus packing, tracking,
receipt, fulfilment and Payluk release regressions.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_courier_collection.py verification/test_shipping_packing.py verification/test_shipping_booking.py verification/test_shipping_tracking.py verification/test_fulfilment_lifecycle.py verification/test_receipt_confirmation.py verification/test_payluk_release.py --tb=short
```

The workflow TestClient uses synthetic authentication/CSRF dependency overrides;
actual merchant ownership and database/domain checks remain active. This does not
replace the existing independent cookie/CSRF security evidence. Provider I/O is
synthetic and real external HTTP is blocked by verification fixtures.

**34 desktop/mobile browser checks passed**, using the real React components and
HTTP fixtures. The added cases exercise separate booking/collection requests,
required physical acknowledgment, server-derived metadata, no delivery OTP,
no raw IDs and visible booking errors. The first new browser run found ambiguous
selectors in a fixture rendering both buyer and seller simultaneously; the fixture
now exposes separately named perspectives. Financial/behavior assertions were not
relaxed and no product failure was concealed.

```sh
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:controls
npm run type-check
npm run lint:baseline
npm run build
npm run build:vinext
```

All commands passed. Application security Ruff, focused import/error checks, diff
checks, tracker generation and release-map validation also passed. No new endpoint
host, key, schema, test-only runtime branch or provider dashboard change was made.
No fresh simulator send, physical courier delivery or Payluk transaction was
performed during this slice. Prior missing-signature evidence remains open.

## Remaining integrated-delivery work

The [handover flow](../../commerce/courier-handover-flow.md) records the exact
remaining rider/recipient code channel, waybill handling, canonical pickup-to-order
bridge and partial collection/cancellation reconciliation. This slice records
seller-reported collection; it does not implement automatic carrier-authorized
physical handover or buyer acceptance. Those are required for end-to-end courier
launch verification. Current portal URL is reported unset by the owner and must
be verified in the correct account/Test/Live setting, independent of historical
callback traffic. No dashboard was modified.

T-02 is in progress for that remaining integration; historical booking/polling
acceptance and the owner's successful store-pickup/Payluk journey remain intact.
