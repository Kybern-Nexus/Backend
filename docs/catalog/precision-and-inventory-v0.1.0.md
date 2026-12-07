# Catalog precision and inventory contract

Version 0.1.0, 2026-10-20. D-02 engineering decisions; financial allocations remain
DEC-12. This does not select a payment/stock provider race protocol (DEC-01/C-02).

## Money and quantity representation

Launch currency is NGN. Monetary values are integer kobo, never floats; PostgreSQL
uses BIGINT. API prices/totals are bounded to 9,007,199,254,740,991 kobo so JSON and
browser integers remain exact. Browser naira entry parses decimal text through
BigInt, rejects more than two fractional digits and converts only bounded values
to JSON integers. Currency expansion requires an explicit scale contract.

Quantities and conversion factors use PostgreSQL NUMERIC(24,6). API inputs are
plain decimal strings (or exact integers), no floats, exponents, NaN or infinity.
The supported absolute quantity range is 10^12 base units, at most six fractional
digits. Excess precision is rejected rather than rounded. Counted goods require
whole base items. Measured goods may use fractional base stock. Rounding product
conversions to fit storage is forbidden; merchant conversions must be exact.

A product defines its base stock unit, quantity kind and price-basis quantity.
All asking/minimum prices on that product/its variants are per that same price
basis. Each variant has independent physical stock. Selling measures on one
variant share that variant's stock through an explicit base-units-per-measure
factor. A base-unit measure must have factor one. A custom name needs a merchant
size explanation and an explicit factor; PricePal must never invent it. Variants
and measures carry category-appropriate bounded attributes/descriptions.

For example, with stock in kg, a merchant may define a cup as exactly 0.25 kg.
Fourteen cups and 3.5 kg consume the same 3.5 kg of that variant. Neither changes
stock merely by obtaining a quote. Unit minimum and increment are validated in
the requested selling unit; allowed quantities are multiples of the increment,
not offsets from the minimum. Conversion and minimum/increment facts are immutable
once created; disable an obsolete measure and add a clearly named replacement.

Line asking price = asking kobo × converted base quantity ÷ price-basis quantity,
rounded once at the line boundary, half up. The corresponding private floor rounds
up. If that ceiling exceeds a half-up listed total, the listed total is raised
to the ceiling; rounding never creates a below-floor quote. The floor itself is
not included in public responses. Integer rational arithmetic
avoids intermediate decimal/binary rounding. Publication checks the smallest
allowed quantities; line totals outside the supported money range are rejected.
No split of fees/discounts/delivery/refunds is authorized by this catalog rule.

## Publication and privacy

Products start as drafts. Publishing requires an active variant and an active
valid selling measure on every active variant. A negotiable variant needs a
positive effective minimum no higher than its asking price; equality is allowed.
Variant overrides take precedence over product defaults. Blank variant overrides
inherit the product price/minimum. Non-negotiable products need no minimum.
Updates to published prices/settings run the same validation atomically.

Only published products of active, nondeleted stores appear publicly. Buyer DTOs
use explicit allowlists: no private minima, exact internal balances, stock reasons,
external sale totals or owner credentials. Owners receive the private management
projection only through cookie-authorized merchant routes. Available flags and
quotes recheck the selected variant/measure and store accepting-orders setting.
No preorders are supported; an unavailable selection returns 409. A quote is an
availability observation with product/variant versions, never a reservation or
payment promise. C-01/C-02 must revalidate and use the chosen stock/payment protocol.

## Stock transactions and history

All merchant writes resolve the current authenticated merchant's one store.
A shared store lock blocks concurrent store suspension/deletion; product and
variant row locks serialize stock/version changes. Unrelated products may change
concurrently. Each movement changes the balance, appends history and increments
product/variant versions in one caller-owned transaction. Negative available stock
is rejected. A database constraint also prevents on-hand falling below reserved
stock. D-02 exposes no reservation writer; C-02 owns that protocol.

Types: restock increases stock, external sale and damage/loss reduce it, correction
uses a signed nonzero delta. Every change needs a reason and a client command UUID.
Unique variant/command identity and normalized input fingerprints make retries
idempotent; reusing an ID for different details returns 409. Explicit expected
versions prevent stale edits. Replays are recognized before version comparison.
External sales are merchant-recorded facts, not verified marketplace purchases;
optional actual sale totals remain private. They create no MartsPlaza payment,
order or commission. Stock adjustments may record measured physical quantities
outside customer purchase increments, but must retain exact conversion/whole-item
rules. Historical entries cannot be updated/deleted directly; correction is a new
entry. Cascading removal by a database administrator deleting the parent aggregate
is permitted for controlled test cleanup/retention; no merchant hard-delete API
exists. Production retention and database privileges remain release work.

The browser retains an unacknowledged command in memory for retry with the same
form details, including the original expected version. A stock refetch must not
replace that command. Once acknowledged, a new submission is a new movement.
This does not promise persistence of pending commands across reload/navigation;
check history before intentionally re-entering an uncertain operation after that.

## Module boundaries

New authoritative tables are catalog_products, catalog_variants, catalog_units
and catalog_stock_movements. Legacy product HTTP CRUD is unmounted and the home
feed uses the public catalog projection; legacy catalog rows/localStorage drafts
are not imported or presented as valid inventory. Existing historical ORM tables
are retained for legacy commerce tests until the later modules replace them.
The old browser add-product paths redirect to `/inventory`.

Catalog changes increment stable versions for D-03. No search message is sent to
an unimplemented consumer. D-03 adds projection outbox/handlers and full reindexing
from these tables. Bounded catalog.write/catalog.stock/catalog.quote traces and
metrics complement generic HTTP signals; no names, minima, quantities, reasons
or SKU values are telemetry dimensions. Stock history is authoritative audit.

## Seller listing usability update — 2026-12-07

`POST /api/v1/catalog/merchant/products/{id}/variants` accepts an omitted,
null or blank `sku`. The server generates `MP-` followed by a random UUID's 32
uppercase hexadecimal characters. Custom codes remain optional, up to 80
characters, case-sensitive and unique within a product, including inactive
variants. The existing database unique constraint remains authoritative; generated
collisions retry up to three times under the parent-product lock. No migration is
required. An omitted/blank code in a variant PATCH preserves its existing code.
A duplicate custom code returns 409 with an actionable product-code message.
Variant create/update responses additionally include `product_version`.

Variant create/update and legacy stock movement requests accept optional
`expected_product_version`; existing clients remain compatible. New listing saves
send it alongside variant version checks to detect concurrent edits/reservations.

`POST /api/v1/catalog/merchant/variants/{id}/availability` accepts:

```json
{
  "command_id": "47d589df-30d3-4c08-8b15-c7f102950dba",
  "expected_version": 3,
  "expected_product_version": 8,
  "available_quantity": "12"
}
```

This merchant-only, CSRF-protected endpoint sets the **unreserved** quantity.
The server locks parent then variant, checks versions, and records the difference
as a correction in the existing stock movement ledger, with the authenticated
actor and a server-controlled reason. Reserved stock is preserved: physical stock
becomes target available plus existing reserved stock. Zero is valid and never
implies availability. Counted stock must be whole; measured stock keeps exact
six-decimal arithmetic and existing bounds. A correction must be exactly
representable through an existing active selling unit; otherwise it is rejected
without guessing a conversion. The response is the merchant variant DTO plus
`product_version` and `stock_adjusted`.

Successful corrections replay safely by command ID and request fingerprint;
reusing a command with different details returns 409. Replay returns the current
variant without another movement. A no-op writes no zero-quantity ledger row;
it remains subject to version checks. Stale writes return 409. Legacy movement
fingerprints are unchanged when the new optional field is absent.

The browser now creates a Default option for simple products, discloses variation
configuration only when selected, preserves saved attributes and inherited/own
price and minimum settings, and hides rather than deletes saved options. Photos
remain product-level; variant photos are not supported by this schema.
