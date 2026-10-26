# C-01 financial calculation foundation — 2026-10-26

## Implemented scope

Known delivery charges in newly prepared checkout reviews now carry a versioned,
immutable per-line allocation. The approved basis is final merchandise value.
Unknown charges remain unknown; pickup charges are not classified as delivery.
The review still has no payable amount, order, charge, reservation or refund
operation. Existing reviews remain readable and revalidate only their recorded
fields; no historical snapshots are rewritten.

Calculation policy `merchandise-proportional-largest-remainder-v1` uses integer
kobo. First allocate each line's floor share; distribute the remaining kobo to
largest fractional remainders, with immutable internal line keys breaking ties.
This is an engineering rounding convention for the approved proportional basis,
not a new fee or change to customer totals. Reordering request lines cannot
change allocation, and every allocated sum equals the delivery charge exactly.

The provider-independent commission calculator uses the approved 3% final-item
rate, rational half-up rounding to kobo and an explicitly supplied waiver flag.
It does not infer waitlist membership or store activation. It is not yet connected
to automatic merchant billing, because those authoritative facts and the precise
activation event still need implementation and policy definition. No Payluk rate
or GIGL tariff is hardcoded into business calculations.

A full-line original-delivery refund component returns the frozen line share for
seller fault and zero for change of mind. It is calculation only; authorization,
partial quantities, return shipping, commission reversal, provider refunds and
execution state belong to later completed policies/workflows. Never treat this
helper or a checkout review as permission to move funds.

## Validation

Pure tests cover the approved ₦10,000/₦5,000/₦1,500 example, deterministic tied
remainders under every input permutation, zero-value lines, invalid amounts,
explicit waiver handling and 300 generated conservation/exactness scenarios.
Real database integration verifies persisted delivery allocations, unchanged
revalidation and no payment/stock authority. Pickup and unknown-delivery reviews
explicitly retain no delivery allocation. Full verification: **534 passed in 55.17 seconds**; pure allocation tests:
**10 passed**. Results and source hashes are recorded in E-C01-010.

## Explicit remaining work

C-01 remains in progress. DEC-12 still requires discount/other-charge allocation
and partial-quantity refund rules. DEC-08 retains commission reversal, provider
fee payer and waiver eligibility/event details. Payluk capability/contract tests,
GIGL intra-Akure quotes/pickup and prepaid shipping cash flow remain external
integration work. No provider is activated by this slice. Ledger, payout, return
and dispute acceptance are not marked complete. See `../sequence-and-blockers.md`
and `../../product/launch-commercial-policy.md` for confirmed versus open rules.
