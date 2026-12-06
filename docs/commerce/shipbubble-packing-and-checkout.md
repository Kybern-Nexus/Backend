# Confirmed packing, checkout and paid delivery

This is the current issue 6 contract. It supersedes the former fixed-weight
checkout and automatic-booking implementations. MartsPlaza delivery uses the
same application paths with either provider environment; change credentials and
configured endpoints, not application logic. Nationwide serviceability comes
from actual Shipbubble responses, not an assumed Akure-only coverage rule.

## Merchant setup

After pulling both repositories, run the normal API migration command through
`t02e20261125a` (`venv/bin/alembic upgrade head` inside the API container). Keep
existing Compose port overrides. Recreate API/workers when changing configuration.

1. Open **Delivery and pickup** (`/fulfilment`). Enable MartsPlaza courier delivery
   in fulfilment settings. Customer pickup is a separate option requiring a
   physical location and opening hours.
2. In **Collection address and packing**, enter the actual collection contact,
   Nigerian telephone, street/landmark, city and state. These are required even
   if customers cannot collect from the store. No city or phone is fabricated.
3. Add a named reusable profile. Explicitly choose a current shipping category,
   matching product base unit, content weight in kg per base unit, and measured
   empty-packaging weight and length/width/height for each pack capacity.
4. Assign profiles to variants using their product/variant names, or explicitly select a store default for the same quantity kind and base unit. Specific assignments take priority; merely saving a compatible profile never makes it a default. Save. A profile
   with a different quantity kind or base unit cannot be assigned. Stale edits
   cannot overwrite another session's changes.

Request a fresh checkout after configuring profiles: older saved quotes do not contain the confirmed packing plan. Already-paid legacy orders are retained for internal review, never silently rebuilt with invented details.

For known mass units (kg/g/mg/tonne), content weight equals the exact mass conversion; add packaging tare separately. No default weight, box dimensions or shipping category is invented. Old incorrect saved weights must be reviewed and saved.

Products remain publishable without profiles. Such selections cannot use courier
checkout until configured; eligible store pickup remains available. Saving a
profile is confirmation that its dimensions accommodate up to its stated capacity,
including underfilled parcels. Profiles are reusable, not invented estimates.

## Quantities and parcels

- Convert purchased units using their catalog base-unit conversion. Never truncate
  fractional quantities. Keep different cart selections in separate parcels;
  cross-product consolidation is not inferred.
- Split using full largest packs, followed by the smallest pack fitting the
  remainder. With capacities 1 and 3, four shirts use a three-pack and a single.
- A 7.5 kg purchase in a 10 kg-capacity bag is declared as 7.5 kg plus the bag's
  tare, using that bag's actual dimensions. The buyer does not buy 10 kg.
- Round physical shipping weight upward to the next gram; never reduce measured
  content. Allocate declared merchandise value exactly in integer kobo across
  resulting parcels. Declared value uses current agreed merchandise amounts;
  checkout promotions remain the commerce module's financial responsibility.
- A maximum of 100 parcels per basket is an application safety bound. Quantities
  exceeding it receive a clear unavailable result before payment, never an
  instruction to wait for the merchant to invent a package.

The implemented Shipbubble wire operation accepts one `package_dimension` and
one rate token per booked shipment. Each resulting physical parcel receives its
own actual rate request and durable booking fence. `package_items` is not treated
as an undocumented multi-parcel API. Provider-backed multiple-label acceptance
still needs a sandbox/production account exercise; synthetic acceptance is not
represented as that evidence.

## Buyer checkout

`POST /api/v1/commerce/shipping/checkout-rates` resolves the current priced cart,
validates the actual collection/destination addresses and configured categories,
and quotes every parcel. Provider pacing is shared with merchant preparations.

Courier selection is server-side. The default score weights price 60% and
reported transit time 40%; equal results use deterministic price/time/reference
ordering. Unknown transit time ranks after known estimates, rather than becoming
an invented 72-hour promise. `SHIPPING_SELECTION_PRICE_WEIGHT` (Compose
`MP_SHIPPING_SELECTION_PRICE_WEIGHT`) configures that balance.

The response contains one selected **MartsPlaza delivery** option and the sum of
its parcel fees. Buyers choose delivery or eligible pickup, not courier brands.
The review labels merchandise, delivery and total separately and shows the
provider's estimate. There is no separate courier-acceptance prompt.

A quote is bound to actual selections, quantities, agreed amounts, packing revision
and destination. Reusing it for changed details is rejected before payment.
Rechecking an already-submitted unpaid order uses its saved selections, not the
buyer's now-cleared or subsequently edited cart. Delivery without a live quoted
plan is rejected: the legacy merchant fixed-fee fallback is deferred.

## Paid order booking

The buyer's delivery fee locks when payment succeeds. Dispatch booking uses the
original quote's encrypted packing plan, quantities, collection and destination
contacts. Later merchant profile edits cannot rebuild the parcel differently.

Each parcel has a deterministic order-bound quote/fence. Existing bookings win
on replay. Unknown/submitting/review outcomes stop further parcel submission and
cannot be re-created with another nonce. All parcels are returned and shown in
the merchant order record, with their own courier tracking codes when assigned.
Changed paid quantities use new scope-bound parcel identities; stale prepared
labels cannot be submitted.
Private Shipbubble lookup references are never substituted for tracking codes.

If tokens expire before booking, the server revalidates the saved addresses and
requotes the same parcels. Existing confirmed debits plus remaining proposed
debits must fit within the remaining paid delivery allocation. Services are filtered
against the original measurable transit promise, and selection reserves enough
budget for all remaining parcels. If no suitable combination fits, an internal
settlement-review case stops spending. The order price and buyer bill remain unchanged; there
is no supplemental checkout or request that the buyer resolve courier pricing.

Payment/stock proof, packing stage, outstanding cancellations and current packing
scope are checked before courier submission. The HTTP action also rejects stale
fulfilment revisions before doing provider work. A booking is not courier pickup,
buyer receipt, or financial release authority.

## Exceptions that remain explicit

- Pre-booking partial cancellations are automatically repacked from frozen rules
  and conversions. The remaining delivery allocation and unencumbered funds cap
  spending. Existing physical labels are never duplicated after a later scope
  change: carrier cancellation/reconciliation is required before another shipment.
- This work does not establish Shipbubble wallet funding/settlement arrangements,
  resolve historical create-versus-lookup fee discrepancies, or certify real
  Nigerian routes and callback delivery. These remain provider acceptance gates.
- An ambiguous label creation without a canonical reference still needs provider
  investigation; no unsafe POST retry or speculative second shipment is offered.
- There is no inferred cross-product consolidation or live-map UI.

These exceptions are recorded in T-02's tracker, not marked as verified launch
acceptance. See the [issue 6 evidence](../implementation/evidence/shipping-packing-checkout-review.md).


The [completion evidence](../implementation/evidence/shipping-issue-6-completion.md)
records automatic cancelled-quantity repacking, actual sandbox full/partial label
acceptance and the remaining unverified provider-origin callback check.

## Optional actual-provider diagnostic

Normal merchant and buyer flows use the application UI/API, with the configured
provider endpoint and key. The following is an engineering acceptance tool only;
it never runs against live credentials, application/customer databases or Payluk.
It needs the host checkout's verification dependencies and local PostgreSQL.
Set `TEST_DB_HOST`, `TEST_DB_PORT`, `TEST_DB_USER`, `TEST_DB_PASSWORD` privately if
the local PostgreSQL connection differs from the verification defaults. Existing
Compose port overrides must be preserved. The sandbox key is read from private
`.env`/`.env.compose` configuration; it is not a command-line argument.

```sh
.venv/bin/python -m verification.shipbubble_acceptance init
.venv/bin/python -m verification.shipbubble_acceptance prepare
.venv/bin/python -m verification.shipbubble_acceptance book
.venv/bin/python -m verification.shipbubble_acceptance refresh
.venv/bin/python -m verification.shipbubble_acceptance report

# A distinct retained scenario for pre-booking half-quantity cancellation.
.venv/bin/python -m verification.shipbubble_acceptance prepare --run partial
.venv/bin/python -m verification.shipbubble_acceptance partial --run partial
.venv/bin/python -m verification.shipbubble_acceptance book --run partial
.venv/bin/python -m verification.shipbubble_acceptance refresh --run partial
```

The guard permits only sandbox keys and the dedicated
`backend_shipbubble_acceptance` database. `init` creates/migrates that database;
it does not reset an existing one. The payment/stock evidence is synthetic and
is never reported as a Payluk-funded transaction. The resulting real sandbox
quote/label records and booking fences are retained. Do not remove the private
session manifest to retry an uncertain booking.

After configuring the account's Test Webhook URL, `simulate` invokes the documented
provider simulator for retained sandbox labels. A simulator acknowledgement is
not equivalent to confirmed receipt at the application. Check authenticated intake
and canonical tracking separately; unknown shipments are never adopted into a
store simply because their notification has a valid account signature.

## Collection boundary update — 2 December 2026

Courier booking and physical collection are now separate merchant actions. The
booking endpoint leaves the order packed. All current parcel bindings and explicit
seller handover consent are required before collection is recorded. Buyer delivery
codes cannot be verified through a merchant pickup route; the rider/recipient
channel remains a separate completion requirement. See
[courier handover flow](courier-handover-flow.md) for the implemented stages and
remaining last-mile work. Current portal webhook configuration is reported unset
by the owner and must be checked separately from historical callback logs.
