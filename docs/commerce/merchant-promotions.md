# Merchant promotion review settings

C-01 provides one versioned fixed-NGN promotion per store. It is disabled by
default. Merchants can name it, select all or up to 100 current products, choose
Nigeria-time start/end dates, and explicitly include accepted negotiated deals
(excluded by default). The amount applies once across eligible lines of one store
checkout. Coupons, percentage discounts, stacking, redemption caps and funded
orders are not implemented in this slice.

`GET/PUT /api/v1/commerce/promotions/merchant` use the authenticated merchant's own
store, private/no-store responses and CSRF protection on writes. PUT requires
`expected_revision`. Concurrent different updates conflict; identical retries are
safe. Product ownership and non-archived state are validated on the server.
Selected product names accompany private settings so the UI never asks for IDs.

The cart returns an active, buyer-safe preview. Buyers explicitly opt in before
preparing a checkout review. Preparation locks the configuration and checks its
revision, amount, eligibility and dates against authoritative product/agreement
prices. A discount cannot exceed the eligible goods amount. Exact integer-kobo
largest-remainder allocation assigns any remaining kobo deterministically.
Changing configuration or expiry requires a fresh review; a saved review remains
immutable and command replay returns the original snapshot.

Each line records its agreed amount before promotion, allocated discount and
actual paid merchandise amount. Commission estimates use the agreed amount
before promotion; original delivery allocation also retains those agreed weights.
Private financial review records contain those bases while buyer responses omit
private commission and waiver details. Review expiry cannot exceed promotion end.

Known commission shortfalls are rejected. Provider fees, taxes, final seller net
and payable total remain unknown. Fee validation is explicitly pending; no
promotion authorizes payment, stock reservation, commission locking, redemption
or an order. Before payment, C-02/order coordination must revalidate eligibility,
obtain authoritative provider charges, reject any total fee shortfall and lock
benefits/commission at confirmed payment time. The waitlist waiver is not locked
by a review. Payluk/GIGL activation remains user-deferred.

UI entry: merchant dashboard → Store promotions. Cart and checkout summary consume
real API terms. Forms reuse the approved merchant layout and design tokens; the
handover has no dedicated promotion screen. Dates are explicitly Nigeria time
(UTC+1), independent of the browser's local timezone.

Verification: `verification/test_merchant_promotions.py`, the final promotion case
in Frontend `e2e/identity.spec.ts`, and
`scripts/verify_promotions_migration.py`. Only isolated/disposable databases are
used. A populated settings table blocks downgrade; store cleanup cascades settings.

The C-01 unpaid-order flow now copies the allocated promotion and private estimate
bases atomically when the buyer explicitly submits the review; see
[unpaid checkout orders](unpaid-checkout-orders.md). It rechecks promotion
eligibility/revision/expiry and retains unknown final charges. This does not
redeem a paid promotion or lock commission/benefit eligibility.
