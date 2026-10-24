# C-01 merchant fulfilment checkpoint

Merchant settings now support physical store pickup and seller-arranged delivery.
Both start disabled. Pickup requires a declared physical collection address and
an explicit physical-location confirmation; this is a merchant declaration, not
platform verification. Delivery coverage is selected Nigerian states or a
merchant declaration of nationwide coverage. Platform-connected nationwide
delivery and actual address/product serviceability are not implemented here.

Fees are exact integer kobo. A blank fee means confirmation is needed; only an
explicit zero means free. Pickup readiness and dispatch settings are bounded to
seven days. Estimated delivery days are merchant estimates after dispatch.
Unknown timing remains unknown. This version uses one flat declared fee per
store checkout, without inventing distance, weight or carrier pricing.

Only the eligible owning merchant can edit settings. Revision checks reject
stale changes, identical writes are idempotent, and checkout snapshots take a
consistent settings revision. Public responses exclude disabled method drafts.
The buyer selects fulfilment by store name, enters a delivery address when
needed and reviews the exact terms. Changed settings reset the selection; failed
review requests refresh current options. Internal identifiers remain internal.

Immutable checkout reviews include selected method, merchant terms, fee and
recipient details. Reviews are private to their buyer; another buyer or the
merchant cannot read them through the buyer endpoint. Known items plus a known
fulfilment fee may be displayed, but payable totals remain unset and payment is
not enabled. Missing terms require confirmation. No order, payment or stock hold
is created, and other stores remain in the cart.

Validation results are recorded in E-C01-005 and the accompanying working-tree
source snapshot. The migration refuses to discard populated fulfilment settings;
empty rollback/re-upgrade preserves parent checkout reviews. Checkout review and
cart rollback guards were also checked at the current migration head.

C-01 remains in progress. Final checkout validation and DEC-12 financial
allocation remain; this checkpoint does not resolve custody/provider capability,
connected platform delivery or the launch retention policy for recipient data.

## Verification

- Full isolated backend verification: **468 passed**.
- Focused fulfilment/cart checks: **21 passed**, including six fulfilment cases.
- Real browser integration: **19 passed**, including merchant save/reload,
  pickup and delivery reviews, exact fees and merchant denial of buyer reviews.
- Production frontend build and its TypeScript validation: passed.
- Changed implementation-file ESLint: passed. Lint baseline: unchanged existing
  nine errors and one warning; full lint still fails these known findings.
- Checkout/fulfilment and cart migration rollback/data guards: passed.
- Source hashes: `c-01-fulfilment-source-snapshot.json`, evidence E-C01-005.

Changes are local and uncommitted; this is not a deployment or live-provider test.
