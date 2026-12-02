# Multi-item Payluk checkout — implementation and contract boundary

Work started 2 December 2026 after the owner's launch review. One checkout/payment
per store remains the product rule; different stores still have separate payments.
This document does not enable multi-item payments or claim completed acceptance.
The currently enabled one-line STANDARD flow and its accepted evidence remain intact.

## Owner confirmation and current public API

The owner reports that Payluk described a payment-splitting endpoint for multiple
sellers, applicable to multiple items from the same store: accepted/undisputed
amounts can clear while disputed amounts stay held. No route name or example was
provided. Retain that capability confirmation; obtain the exact protocol mapping
rather than inventing a route or treating all SPLIT operations as equivalent.

Current public references checked on 2 December:

- https://docs.payluk.ng/api-reference/milestone-escrow/create-milestone-escrow
- https://docs.payluk.ng/concepts/milestone-escrows
- https://docs.payluk.ng/api-reference/escrow/update-additional-fee
- https://docs.payluk.ng/api-reference/milestone-escrow/confirm-milestone
- https://docs.payluk.ng/api-reference/disputes/resolve-dispute

The published milestone-create schema supports `whoPays: seller` and optional
per-milestone `customerId` beneficiaries. The additional-fee route supports both
STANDARD and MILESTONE escrows; delivery is a separate merchant-wallet credit at
final completion, not a seller milestone credit. The installed Payluk skill 1.0.2
references saying buyer-only/no milestone delivery are superseded on these points
by the current public schema. Do not change the approved seller-paid fee policy.

Published milestones provide one parent funding event and identifiable child
releases. A new basket can use one child per immutable order line; one-line orders
must remain STANDARD (no dummy milestone). A public title uses a meaningful item
name/variant with a line ordinal; internal UUIDs remain in backend provenance only.

The currently published dispute-resolution body has no item/milestone selector.
It resolves all still-held milestones together and closes the parent. That route
must not refund or release unrelated held items. It is not proof of the selective
split/refund route described in the meeting. Never auto-confirm unrelated items
to reduce the held pool before refunding a disputed item.

## Implementation now

`api/infrastructure/payluk_basket_plan.py` validates the complete immutable cart,
NGN/kobo totals, unique line keys, real names, original promotion commission bases
and the one store delivery charge with its accepted proportional allocation.
It constructs stable public ordinal titles and binds returned milestones
one-to-one by title, exact amount and the original seller, independent of response
array order. Unknown fees/taxes and store-credit funding are not guessed.

The child-to-line mapping cannot accept missing/duplicate children, changed
amounts, another beneficiary or already-released records. It grants no payment,
refund, stock or release authority. Store credit remains a separate funding path.

`payluk_milestone_contract.py` now provides exact JSON create, bound read and
buyer-scoped confirmation transport through the existing configured client. Test
and live have the same payload rules. Explicit command markers bind the original
private item manifest and public HTTP payload; a marker does not prove a database
commit or grant authority. The future service must commit/recheck its durable
order/account/credential claim before calling. No request retry or financial
activation is introduced. Reads require all original child identities.

`require_complete_held_scope` rejects a documented whole-parent resolution when
any unrelated item remains pending. This guard does not turn a generic SPLIT into
a selective refund API. Acknowledgments and child status alone are not cash proof.

No production checkout restriction has been removed by this first implementation
slice. Transport/manifest checks are locally implemented. Versioned durable provenance,
capture, child release, commission/delivery receipts, safe refund handling and
provider-backed normal-user browser acceptance must be completed before enabling
multi-item checkout. Existing v1 sealed bindings must not be rewritten or converted.

## Required financial mapping

1. Commit a parent create fence before HTTP; preserve unknown outcomes without
   creating another escrow. Bind exact child identities to all original cart lines.
2. Validate the parent and full child set before funding, plus the same buyer,
   store owner, provider environment/account, total, delivery and confirmed fees.
3. Apply one canonical payment observation and atomic stock/ledger allocation
   for the whole order. The existing commerce core supports multiple lines.
4. Release only buyer-confirmed eligible item quantities, using the child's exact
   provider identity and verified matching seller credit. A released child is
   distinct from parent completion and from delivery/company commission receipts.
5. Keep holds item-scoped. Never use a whole-parent resolution for a single item
   while any unrelated item remains held. Actual splits/refunds must conserve
   the provider-held pool and preserve original fee/return/funding rules.
6. Reconcile real company commission and waitlist cash effects without cloning
   one provider receipt into several local receipts. Check provider rounding and
   canonical cash attribution, including odd-kobo and identical-price lines.
7. Validate multi-item checkout, replay, stock races, one-item disputes, partial
   quantities, cancellation, refunds and independent payouts through real APIs/UI.

## Focused Payluk clarification draft — not sent

Hello Payluk team,

In our meeting you described splitting a payment across sellers, also usable for
multiple items from one store, so accepted items can settle while disputed items
remain held. Please share the exact endpoint and request/response example.

Is this `POST /v1/escrow/milestone/create` with one milestone per item, or a separate
split-payment API? Please show a three-item example where A is accepted/released,
B is refunded and C remains held. The public dispute-resolution route appears to
resolve all pending milestones, with no selector. Which fields/routes preserve C?

Please also identify the child reference on seller credits, refund credits and
company commission transactions, and confirm fee rounding and the delivery-fee
settlement/refund behavior for such a split. We retain seller-paid processing fees
and require buyer acceptance before an undisputed item releases.

Thank you.

This draft sends no message and reopens no already-confirmed custody/KYC policy.


## Recorded local validation

E-C02-045 records **69 passing checks**, including exact kobo, original delivery
shares, private identity rebinding, malformed/changed provider children, both
configured environments, no retry/redirect, real two-line order planning and the
existing one-line checkout regression. One pre-existing sandbox browser case was
not run because its explicit browser opt-in was unset. No actual provider write,
funding, new multi-item browser flow or selective refund was exercised or enabled.
