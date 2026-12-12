# PR36 shipping and fulfilment defaults repair — 2026-12-12

Reviewed PR36 through `d4e0c3c` (including the later store-settings seeding
change). Scope: findings 5 and 6 of the PR36 review, plus the failing fulfilment
default test. No live courier request, quote, booking or payment was performed.

## Corrected behavior

- Store creation may seed revision-zero settings rows, but those are canonical
  empty/unconfirmed settings. Delivery and pickup remain disabled; fees,
  preparation/dispatch promises, origin and packing facts remain unset.
- A physical address and opening hours do not confirm a collection arrangement,
  free pickup or a preparation deadline. Existing explicit merchant pickup
  confirmation and physical-hours validation are retained.
- Address strings, account telephone numbers and store names are never promoted
  into an authoritative courier origin. No address-text state inference,
  fallback Lagos state or state-as-city inference remains in shipping packing.
  A saved structured origin must include merchant-supplied city and state.
- No generic count-unit weight, category, dimensions or tare enters parcel
  generation. Applicable profiles/default assignments must be explicitly saved
  by the merchant. Mass-unit conversions do not establish packaging or category.
- Revision-zero rows, including rows seeded by the uncorrected PR, remain
  unconfirmed and cannot authorize pickup, delivery rates or packing. The first
  explicit settings PUT advances to revision one even if it matches an existing
  draft. Previously confirmed positive-revision merchant settings keep their
  existing semantics. No stored settings are deleted or silently rewritten.

PR-created revision-zero defaults therefore require merchant re-confirmation.
A seller must review real origin, applicable category, content weight, package
capacity, tare and dimensions before delivery quotes can proceed. Existing
structured-origin/courier coverage checks still apply; these repairs do not
promise nationwide provider serviceability.

## Regression coverage

`verification/test_shipping_defaults_review.py` covers canonical defaults, missing
structured city/state rejection, an actual store created with address/phone/hours
without auto-confirmed pickup or parcels, and a real counted 50 kg rice-bag cart.
Unconfirmed revision-zero rows cannot produce a rate; after explicit merchant
confirmation, the parcel uses the supplied 50 kg content plus 0.2 kg tare and
real supplied dimensions, not a generic 1.2 kg parcel. Existing delivery fixtures
that intentionally represent confirmed configuration use revision one. The
sandbox acceptance helper uses the actual saved fulfilment revision.

Validation commands/results are recorded in the parent review evidence. No Git
commit or push was made by this subtask.
