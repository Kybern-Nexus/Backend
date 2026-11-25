# Shipping booking response: provider reference versus courier tracking

Follow-up to the 24 November 2026 upstream review, baseline Backend `62b47ef`.
The owner required the failing shipping test to be resolved before continuing.

## Finding and fix

The booking view exposed `ShippingBooking.provider_id` as `tracking_reference`.
The Shipbubble adapter obtains that private lookup reference from `order_id`.
Shipbubble documents the actual courier code separately as
`courier.tracking_code`:
https://docs.shipbubble.com/api-reference/tracking/get-multiple-specific-shipments.

The adapter now normalizes the explicitly supplied courier code independently
of the provider booking reference. The public booking view returns that code
only for submitted or verified bookings, after checking its type, printable
content and bounded length. Missing/invalid codes remain absent; the provider
order ID is never substituted as a fallback. Review/unknown bookings do not
expose the code. Private provider references remain usable internally for
canonical lookup, webhook binding and recovery.

Existing frontend tracking labels and optional dispatch fields already consume
`tracking_reference`; they now receive an actual courier code or no value. No
frontend layout or migration is needed. Older canonical responses without this
field can receive it on their next owned read-only refresh. No new shipment is
submitted for that purpose, and historical merchant-entered tracking events
are not rewritten.

## Validation

The original failing test's assertion that `SB-synthetic` is absent from the
public result is unchanged. Its repeat-booking/no-resubmission and encrypted
storage checks remain intact. New coverage checks public courier codes on valid
bookings, omission under fee review, non-owner refresh rejection, missing and
malformed codes, and normalization through the real HTTPX MockTransport lookup
adapter for both supported response envelopes.

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipping_booking.py verification/test_shipbubble_order_bridge.py verification/test_shipping_tracking.py --tb=short
```

Result: **44 passed**, using real isolated PostgreSQL and synthetic provider I/O.
No live courier booking, external wallet charge or label purchase was performed.
Whitespace checks pass. Changed files introduce no new Ruff findings; existing
adapter/booking/test lint findings remain outside this focused contract fix.

The failure recorded in E-T02-006 is resolved by this follow-up, E-T02-007.
Historical failed evidence is retained. Correct parcel weights/dimensions,
category selection and contact/address inputs remain review issue 6; they are
not certified by this response correction.
