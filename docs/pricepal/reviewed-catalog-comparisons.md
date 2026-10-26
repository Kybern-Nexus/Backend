# Reviewed local catalog comparison source

E-01 supplies `LocalCatalogComparison`, the default internal PricePal comparison
source. It reads PostgreSQL catalog facts only. It performs no network lookup,
text similarity, chat/model extraction, customer-history lookup or external
crawler call. Without eligible operator-reviewed records it returns unknown and
PricePal keeps its existing no-market-context behavior.

## Trust boundary

`record_review` in `api/modules/pricepal/catalog_comparisons.py` is a privileged
operator-ingestion function, **not a merchant/buyer HTTP API**. There is no public
writer and no automatic backfill. A deployment operator/review process with
trusted database authority must inspect actual evidence and supply:

- A canonical identity key covering the exact product/variant/package identity.
- An explicit condition key and common delivery-basis key.
- The exact existing selling unit, named operator and durable evidence reference.
- Explicit aware review and expiry times. No default validity duration is chosen.

These are assertions by the trusted review process, not certifications inferred
by the code. Merely adding brand/model/canonical-looking strings to product JSON,
a matching name/category/SKU, a seller badge, a quoted URL or a buyer/model claim
never creates a record. Operator identity/permissions and evidence retention must
be enforced by the eventual staff ingestion system; that system must not expose
this function directly to merchant authentication. No real merchant mappings are
created by migrations or test fixtures. The table begins empty.

Reviews append with unique record IDs. Latest review wins, including expired,
revoked or corrected reviews; an older matching record never resurfaces. Revoke
by setting `revoked_at` on the recorded review. Corrections append a new reviewed
record rather than rewriting its identity/provenance. Internal provenance is
retained in the existing private decision audit; no verification badge is added.

## Eligibility and current observations

Both target and source need matching reviewed identity, condition and delivery
basis. Fingerprints bind public name, description, attributes and media identity,
variant attributes, explicit unit/conversion/minimum/increment, store location and
actual fulfilment settings/revision. At least one enabled fulfilment method must
have real fee/timing facts; absent or unknown fulfilment is not guessed. Gallery
identity/order is included through the trusted public-media helper. Changes to
those facts invalidate the review until a trusted reviewer appends a fresh one.

Candidates must be in another active, accepting, undeleted store, published and
active, with active selling units and enough unreserved stock for the exact
selected base quantity. Same currency, quantity kind and base-unit token are
required. Cross-unit normalization such as g↔kg is not inferred; without an
explicit supported shared basis it stays unknown. Conversion to a source selling
quantity must fit the exact six-decimal quantity contract, meet its minimum and
increment, and receive a current authoritative public catalog quote.

The source examines at most 64 latest reviewed candidates, then deterministically
uses the lowest eligible public merchandise total. This is a bounded local sample,
not a claim about the entire market. Price is observed at read time, not cached
at review time. Stock/price changes are rechecked; no stock hold, payment or price
promise is created. Common delivery basis is an operator-reviewed equivalence
fact; merchandise totals exclude delivery and do not invent fees or tax.

The existing `load_comparison` consumer still enforces scope, other-store
identity, explicit verification flags and 24-hour observation freshness. Only
an eligible total enters the bounded pricing engine. Source identifiers and
revision remain private; public output uses only the finite `market_context`
reason. Private floors and all existing seller authority limits remain in force.

## Storage and validation

Migration `e01b20261025b` follows discovery `e01a710de231f` and creates only the
review table/indexes. Downgrade refuses to delete nonempty review provenance.
Gallery migration follows it. No external service or configuration key is needed.

`verification/test_catalog_comparison_source.py` exercises real PostgreSQL
catalog/fulfilment records: unknown text matches, current reviewed public price,
revocation/expiry/future reviews, corrected identities without resurrection,
condition/delivery differences, changed facts/photos/terms, missing stock,
paused/suspended stores, unpublished/inactive selections, exact conversion,
wrong scope, public-output privacy and the default engine path. SQL observation
also proves that comparison reads never query private conversations, negotiations
or decisions. Synthetic extra merchants/reviews are transaction-local and rolled
back. Parent verification owns full integration/migration runs and final counts.
