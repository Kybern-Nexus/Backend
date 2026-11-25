# Review issue 6 — actual packing, quoted checkout and paid parcels

This initial evidence is superseded by [issue 6 completion](shipping-issue-6-completion.md) for automatic repacking and actual-provider acceptance. Historical results below remain as recorded.

Recorded 2026-11-25 against Backend `62b47ef` and Frontend `269ce5e` plus
uncommitted issue 6 changes. The preceding tracking-reference fix remains part
of this working tree. No credentials, real shipment purchases or live Payluk
operations were used by these checks.

## Result and scope

Merchant collection/profile entry, matching variant assignments, exact automatic
parcel splitting, per-parcel provider quotes, server-side service selection and
paid-order frozen parcel booking are implemented. No first-category selection,
fixed 1 kg/1.5 kg weights, invented box dimensions, default Lagos origin or fake
contact numbers remain in the automatic checkout/booking paths.

Product decisions and local setup are in
[confirmed packing and checkout](../../commerce/shipbubble-packing-and-checkout.md).
FUL-02/03/08 were updated to the current nationwide Shipbubble/pickup scope.
Merchant-managed delivery is explicitly deferred.

The real order/payment test exposed a defect in the first implementation pass:
packing revalidation incorrectly read the current cart after order submission
had cleared it. The fix reuses the order's saved selections and their current
catalog/agreement prices. Editing or clearing another cart no longer changes the
order's revalidation source. Per-store quoting also excludes unrelated stores'
cart lines from catalog locks and pricing resolution.

Earlier tests that accepted arbitrary merchant delivery fees were updated to the
approved product contract. They now use actual persisted shipping quotes with
synthetic provider I/O, retaining allocation, snapshot immutability and
seller-report-versus-receipt assertions. An old mock-only quote test assumed a
disabled provider could produce a trusted scope; it now verifies disabled-provider
rejection. Actual quote acceptance is covered by the database/payment tests.
No financial/privacy assertion was weakened to accept fabricated shipping data.

## Automated acceptance

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -rs -p no:cacheprovider verification/test_shipping_packing.py verification/test_shipping_preparation.py verification/test_shipping_booking.py verification/test_shipbubble_order_bridge.py verification/test_shipping_tracking.py verification/test_fulfilment.py verification/test_order_fulfilment.py verification/test_shipbubble_checkout_rates.py verification/test_marketplace_cart.py verification/test_checkout_orders.py verification/test_payment_stock_coordination.py --tb=short
```

The final combined suite passed **186 tests**, with the browser case explicitly skipped in that run and then executed successfully with its opt-in below. An earlier run passed 185 tests before the additional address-state consistency case.

Coverage includes measured 7.5 kg contents in a 10 kg-capacity pack, a 3+1 shirt
split, exact kobo allocation, upward gram rounding, real catalog quantities and
prices, stale basket/address rejection, real checkout/order/payment revalidation,
merchant ownership/CSRF/injected-owner protection, stale edits, two-parcel
bookings, profile changes after payment, replays without duplicate charges,
expired-token cost increases without buyer surcharges, durable internal financial
review and ambiguous-label creation without repeat POSTs. Provider state changes
cannot silently move a quoted address to another Nigerian state.

The new `t02e20261125a` migration was applied to isolated `backend_verify` and
successfully downgraded/upgraded after checking the new table was empty. Other
application tables were not removed or recreated.

## Production frontend and browser acceptance

- Type generation/TypeScript: passed.
- Focused ESLint for shipping settings, picker, fulfilment settings, merchant
  orders, buyer order details, shipping planning screen, checkout review, browser runtime and fulfilment types: passed. The order detail’s prior three render-time `Date.now()` purity violations were also fixed using a stable, periodically updated clock; deadline visibility now updates without another user action.
- Next production build (`npm run build`): passed.
- Vinext production build (`npm run build:vinext`): final rebuild passed.

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 MARTSPLAZA_SHIPPING_BROWSER=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipping_preparation.py::test_merchant_browser_validates_addresses_and_compares_quotes --tb=short
```

**1 passed** against production-built Next, real API/cookies/CSRF, PostgreSQL and
Redis, with only provider I/O synthetic. The browser validates standalone
addresses/rates, creates and recovers a synthetic label, then opens the real
merchant fulfilment page, enters collection contact, creates and assigns a
packing profile, saves it via the API and reloads to confirm persistence. The
390 px viewport has no horizontal document overflow. The same account then enables courier delivery, adds a real catalog selection through the API, opens the cart, supplies a delivery address and proceeds through server-selected rates to an unpaid order. The order shows the separate ₦1,500.25 delivery fee, the ₦2,500.25 items-and-delivery total, the provider estimate and the fixed-after-payment notice. This validates the checkout UI against actual application data without starting a provider payment. The saved profile was also inspected in the 1440 px layout.

The first browser attempt found dropdown-label selection ambiguity. Explicit
accessible labels were added to category, base-unit and variant-profile controls;
the same save/reload assertions then passed. Screenshot evidence was visually
inspected against the existing merchant card/field styling. Private artifacts:

- `var/private/validation/shipping-sandbox-1440.png`
- `var/private/validation/shipping-sandbox-390.png`
- `var/private/validation/shipping-packing-390.png`
- `var/private/validation/shipping-packing-1440.png`
- `var/private/validation/shipping-buyer-quoted-order-1440.png`

These artifacts are intentionally untracked and contain synthetic accounts only.
There is no separate approved profile-page design: these controls extend the
approved merchant fulfilment card and named-product patterns.

## Remaining acceptance and exception work

T-02 is **implemented, not verified for launch**. Real provider multi-label,
route, funded-wallet, callback and lifecycle acceptance is still required. The
historical Shipbubble create/lookup fee discrepancy remains an external gate.
The browser/API above do not establish that contract.

A paid item scope changed by cancellation/refund is held for internal packing
review; the original full parcel list must not ship. Automatic recalculation of
those changed paid scopes is explicitly still pending. Ambiguous booking results,
higher provider charges and unprovable/slower replacement timing require internal
investigation. No extra buyer payment or implicit financial authority is created.
