# Paid cancellation: price-only revised deals

A seller can propose a lower price while the buyer's original 24-hour cancellation
wait remains open. The buyer must explicitly acknowledge the latest proposal.
The paid items, full original line quantities and delivery terms stay unchanged.
The card names and prices the full line even when the cancellation request covers
only part of it. Replacements and quantity/delivery changes are later work.

The immutable agreement records the buyer's new merchandise total, original
promotion and commission policy, and the price difference due back. Commission
uses the revised negotiated amount before the original promotional discount.
Known fees must remain covered; unknown additional refund fees are not zero.
Legacy allocations without an authoritative commission rate need financial review.
New payment allocations record the actual rate, including the waitlist waiver.

Explicit acceptance ends that request's cancellation pause but blocks item release
until authoritative revised-price settlement exists. No ledger rewrite, bank
transfer, stock restoration or completed-refund claim occurs. T-05 must consume
the target with verified financial outcomes. Concurrent conflicting disputes,
changes, late acceptance and stale proposals fail closed. Canonical retries use
the same command and body, including after a lost committed response.

The revised-deal implementation lives in `revised_deals.py`; the existing
`retention.py` remains bounded cleanup of never-funded checkout records.
