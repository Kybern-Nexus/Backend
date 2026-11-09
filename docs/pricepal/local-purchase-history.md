# Local purchase-history eligibility

R-01 follow-up, 9 November 2026. This supersedes the earlier statement that the
production composition always uses an unavailable purchase source. It does not
certify live payments, custody or any provider integration.

The existing `LedgerPurchaseHistorySource` now reads authoritative local commerce
facts in the negotiation transaction. No network/model calls or chat-supplied
purchase claims enter this adapter. Guests, ineligible accounts and missing
stores receive unknown history. Claimed guest conversations resolve their buyer
to the real account through the existing participant mapping.

A qualifying purchase is one paid order with a unique sealed sale allocation,
matching confirmed payment terms, no open recovery, and complete item coverage.
Every retained item quantity requires verified handover and buyer receipt
confirmation. Settled refunded quantities may complete the remaining scope; an
order with every quantity refunded contributes zero. Partial receipts, unresolved
disputes, pending/uncertain/failed refunds, missing records and future-dated facts
keep the aggregate unknown. A delivery estimate, dispatched flag, payment,
proceeds transfer or elapsed deadline alone cannot establish purchase completion.
This deliberately follows the current buyer-confirmed order-completion boundary;
automatic release eligibility does not manufacture a buyer-confirmed purchase.

Counts are orders, not quantities or individual receipt submissions. Repeated
reads and split receipt acknowledgments cannot inflate the count. A partially
refunded order can count once only after all kept quantities have confirmed
receipt and every refunded quantity has a verified settlement. Fully refunded
orders contribute zero and cannot earn returning-customer status.

A verified account with no relevant modern orders and no ambiguous legacy orders
has complete zero history. Legacy JSON order records for this store owner—or
legacy records with no attributable seller—make coverage unknown. They do not
become trusted sales merely because a legacy status says delivered. Records for
another identified store owner never become this store's purchase history.

The lifetime scan is deliberately bounded at 100 relevant orders and 500 items.
Exceeding either bound returns unknown, never a truncated count. The adapter
shares locks on scoped orders in deterministic order while reading their facts;
commerce writes already serialize on those orders. Observation-time checks fence
future facts. The provenance hash includes the buyer/store scope, sealed
allocation, item coverage versions, returned quantities and refund operation
states. Private audit retains that revision; the public conversation model sees
only the authorized decision/reasons. SQL/adapter errors propagate and roll back
rather than granting a benefit.

The existing pure engine still requires merchant permission and safe price
bounds. Known zero can enable introductory pricing; at least two qualifying
orders can enable loyalty pricing when the corresponding priority is selected.
Unknown history does neither. Purchase-detail recall, personal size preferences,
adaptive learning and cross-store profiling are not supplied by this count port.

No schema or frontend change is needed. Capacity testing and any future
incremental lifetime projection must preserve these completeness, revision,
transaction and store-privacy boundaries. Real-model naturalness, provider
acceptance and independent security review remain R-01/release gates.
