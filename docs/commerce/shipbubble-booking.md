# Shipbubble booking and recovery

The merchant uses **Courier delivery options** under fulfilment, validates pickup
and destination addresses, obtains current rates and approves one saved option.
The same screen and API run with sandbox or production keys. The test banner is
conditional; production does not require a second integration.

## Submission and recovery

- `POST /api/v1/commerce/shipping/quotes/{quote}/book` requires authenticated
  store ownership, CSRF, an explicit acknowledgement, an internal courier-option
  reference and the exact shipping-wallet debit shown to the merchant.
- The server rechecks quote expiry, account scope, current addresses, configured
  coverage and pickup timing. It selects the opaque provider parameters from the
  encrypted saved quote; the browser cannot supply provider tokens or prices.
- One durable record is committed before calling Shipbubble. A repeated command
  for that quote returns the original booking, including after a timeout. A new
  browser command identifier cannot bypass this fence. Concurrent calls share it.
- The shipping-wallet charge and booking response are encrypted and retained.
  Changed access during provider I/O does not discard a known response.
- `POST /api/v1/commerce/shipping/bookings/{booking}/refresh` reads only the
  provider reference already saved for that owned booking. It never accepts a
  manually supplied shipment reference or creates another shipment.
- Reads retain encrypted observations. Reference, courier, validated provider
  address representations, currency and exact fees must match. Lookup responses
  can omit payment-finality fields; the creation response must already confirm
  the quoted wallet charge before such a lookup can verify the booking. A
  changed fee, adverse payment state or mismatched address remains under review.
- If the create result is uncertain and no provider reference was received,
  recovery needs provider/support investigation. Do not make another quote to
  retry that physical package. Shipbubble's current public contract does not
  establish a safe client-reference lookup for this case.

The booking screen and recent booking history use courier names and prices,
never raw provider/database references. A booking is not pickup, delivery,
buyer receipt or permission to release escrow. This slice does not mutate orders,
stock or Payluk balances. Checkout collection of delivery charges and the platform
shipping-wallet funding model remain separate integration work.

`SHIPPING_ENABLED`, `SHIPPING_PROVIDER`, the Shipbubble key/endpoint,
`SHIPPING_BOOKING_ENABLED`, encryption keys, coverage and pacing are configured
through settings. Compose uses corresponding `MP_` variables. No new schema
revision is required beyond the booking tables already introduced by
`t02d20261119b`; follow the local migration guide after pulling.

## Actual sandbox evidence — 19 November 2026

A fresh sandbox rate was obtained using the earlier validated public Akure and
Akure South addresses with synthetic contacts. One booking was submitted and its
response persisted privately before any subsequent action. Follow-up probes
reused the saved submission and performed GET requests only.

The booking creation response matched the selected shipping-wallet debit
(33,550 kobo). The lookup returned the same reference, courier and provider
address strings, but reported a shipping fee of 7,500 kobo. These are sandbox
observations, not production tariffs. The integration correctly treats that fee
conflict as review; it does not certify the shipment or silently alter the agreed
charge. Shipbubble must clarify the discrepancy before this actual-provider case
can pass acceptance. No live credentials, real shipment or external wallet funding
were used.

The sandbox lookup returns `data` as a one-element list; the documentation shows
`data.results`. Both forms are supported with strict cardinality and reference
checks. Address comparison uses Shipbubble's validated `address` representation,
while the UI uses the provider's human-readable `formatted_address`.

## Remaining integration work

Signed webhooks and automatic tracking are now implemented; see
[tracking and setup](shipbubble-tracking.md). Remaining: order/item linkage and verified handover;
buyer delivery selection and the Payluk delivery-charge bridge; platform prepaid
shipping funding/reconciliation; cancellation/return costs and actual Nigerian route/pickup
acceptance. Booking scope here is one saved quote. Cross-quote physical-package
uniqueness requires the subsequent order/shipment binding.

## Nationwide launch scope

Nigeria is the marketplace and delivery target. Akure is an initial operating and
validation location, not a registration, marketing or shipping boundary. Set
`MP_SHIPPING_ALLOWED_CITIES=[]` and `MP_SHIPPING_ALLOWED_STATES=[]` (the defaults)
to leave Nigerian localities unrestricted. Existing local files with the old
Akure/Ondo values must be updated and the API/workers recreated. The owner's `["*"]` configuration is also supported and is not displayed as a
location in the UI. Other nonempty lists remain optional operational filters. Provider address validation and actual
courier quotes still decide whether a particular route can be booked; no
synthetic rate is substituted for an unavailable route.
