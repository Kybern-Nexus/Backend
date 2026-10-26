# C-01 approved discount and cumulative refund calculations — 2026-10-26

## Policy closed through explicit clarification

The owner approved proportional partial-quantity refunds from actual paid
merchandise; commission based on negotiated/listed price before promotions;
proportional commission reversal; proportional merchant-funded discounts over
explicit eligible items; and rejection of promotions unable to cover commission
and confirmed provider fees. The waitlist uses verified-email matching, a one-time
30-day window from first opening for orders with a published product, and a
payment-confirmation commission lock. Full confirmed rules and provider-fee/
return-shipping responsibilities are in `../../product/launch-commercial-policy.md`.

These approval batches do not waive tax/custody obligations or assert undocumented
Payluk/GIGL capabilities. No original-price/discount clarification remains pending.

## Implemented

`allocate_discount` applies exact largest-remainder shares to eligible immutable
line keys only, rejects discounts above eligible value and conserves each kobo.
`promotion_breakdown` separates the agreed commission basis, allocated discount,
actual paid amount, 3% commission (or explicit waiver), confirmed per-line provider
charges and seller net. Missing charges cannot silently become zero. A negative
line net fails closed rather than creating cross-item subsidy or merchant debt.

`cumulative_refund` calculates cumulative paid-merchandise refunds, original
commission reversals and seller-fault original-delivery entitlements using exact
quantities and rational half-up kobo rounding. Callers must subtract previously
committed cumulative totals under a lock and deduplicate refund commands. Final
quantity refund reaches original amounts exactly; repeated tiny refunds must not
be rounded independently. Separate cumulative fault quantities prevent mixed
return reasons from over-refunding delivery.

The approved example is covered directly: agreed ₦9,000, promotion ₦1,000,
paid ₦8,000, commission ₦270; half quantity returns ₦4,000 merchandise and reverses
₦135 commission, with applicable delivery handled separately.

## Validation and remaining boundaries

Focused tests cover the owner examples, eligible-only discounts, conservation,
commission/discount separation, missing fees, negative seller net (including
waiver cases), cumulative last-kobo reconciliation and mixed refund reasons.
Focused allocation suite: **15 passed**. Full service/broker suite:
**539 passed in 58.13 seconds**. Verification is recorded in E-C01-011. No frontend code changed in
this arithmetic follow-up. Source hashes identify the final reviewed files.

These are internal arithmetic contracts, not a promotion authoring API, billing
activation or refund execution workflow. Actual waiver facts, commission snapshots
at authoritative payment confirmation, durable partial-refund commands, ledger,
provider-specific charges, release/refund recovery, tax treatment and live carrier
serviceability remain their owning implementation/integration work. They cannot
be marked complete because pure calculations pass. C-01 remains in progress and
payable checkout remains disabled. No provider messages were sent or integrations
activated. Pending source changes remain uncommitted/unpushed.
