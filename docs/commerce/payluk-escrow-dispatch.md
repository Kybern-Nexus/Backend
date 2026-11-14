# Staging escrow creation and shared request budget

## Implemented internal sequence

1. Reconstruct the backend-owned payment attempt, single-line commercial snapshot
   and verified customer mappings. Require an explicit delivery-window argument,
   the provider's standard minimum and the supported zero-delivery/zero-tax scope.
2. Reserve the shared PostgreSQL account request budget and commit an escrow-create
   claim before POST. A busy budget returns `deferred` with a due time and creates
   no submission claim. No sleeping or network request occurs under row locks.
3. Make one bounded create POST and encrypt the provider response. Concurrent or
   repeated callers reuse the stored state. An ambiguous result becomes `unknown`,
   never a fresh POST. Cancellation/process loss is quarantined by the sweeper.
4. In a separate, budgeted step, GET the saved escrow token in the seller scope.
   Match the exact saved ID/token, quote amounts, fee, seller ownership, standard
   quantity/state and requested delivery window before committing the order binding.
   Retryable GET failures may resume under bounded attempts; POST is never repeated.
5. The existing checkout-session dispatcher shares that same account budget. It
   defers before consuming its own submission allowance if another request owns
   the lease or the minimum spacing/cooldown has not elapsed.

`payluk_escrow_dispatches` retains the request digest, credential scope, submission
claim, encrypted response, canonical-read claims and attempt count. The digest
binds commercial/customer context, published checkout label and explicit delivery
window. Nonce checks prevent stale responses from overwriting a newer phase.
Foreign keys and populated downgrade guards retain provenance. Migration head is
`c02h20261114c`.

## Labels and correlation

New provider checkout descriptions use the order snapshot's **product and store
names**, not internal payment IDs. Names can repeat: they are never a correlation
key. New order bindings now require the matching **committed create response**
and command digest as well as fresh canonical seller verification. A different
escrow with the same name/price cannot be attached to the attempt. Existing bound
engineering records remain readable; their old description does not authorize
new bindings.

## Shared quota and observability

The account lease uses the same `payluk_api_budgets` table as webhook verification.
It enforces one in-flight request and configured minimum start spacing. Provider
cooldowns apply account-wide; a stale caller cannot clear a newer lease. This is
a conservative application limit, not a claim that API and SDK hosts have the
same provider quota. Manual standalone probes remain outside this budget.
The current conservative 6-second minimum allows about 10 request starts/minute
per shared account. Production capacity planning must confirm the actual account
quota and requests per checkout with Payluk; staging validation is not a throughput
benchmark or approval to lift throttles.

Monitoring now uses five bounded read-only aggregate queries. Escrow/session/read
states and ages use finite labels; IDs, descriptions, tokens and money are never
metric dimensions. Existing review/delay rules include uncertain or stuck escrow
work. `payluk.escrow` spans/durations exclude arguments, responses and raw errors.

## Limits and next steps

- Internal staging functions only. No browser initiation route or automatic create
  worker is enabled. This code makes no application order paid and changes no
  stock or ledger. No additional provider request/payment was made to validate it.
- Creation supports one order line, explicit zero tax allocations and **zero
  delivery charge**, with merchandise at least ₦1,000. Unsupported delivery,
  multi-line or quantity arrangements are rejected, not silently made free or
  pooled. Actual provider fees must match the authoritative quote at binding.
- `max_delivery_days` is a required internal argument. Its successful roundtrip is
  not acceptance of Payluk's seller-claim clock or MartsPlaza's verified-receipt
  release policy. That financial compatibility remains unresolved.
- An ambiguous create may have succeeded without returning its ID. No undocumented
  lookup-by-purpose/idempotency guarantee is invented. Audited operator resolution
  remains pending; never delete/reset a claim to force a retry.
- Budgeted **capture checkpoints** are now implemented behind a separate
  default-off gate (E-C02-012). See [capture workflow](payluk-capture-checkpoints.md).
  Conversion into the payment/stock/ledger coordinator and financial-policy
  acceptance remain incomplete; no public initiation endpoint is enabled.
- Approved consent/onboarding/checkout UI, multi-item/partial-quantity semantics,
  commissions/waivers/refunds/receipt release and production readiness remain gated.

Only isolated verification/disposable databases were upgraded here. Pull/rebuild
and run the migration before using the new code in local development. No new
credentials are required; keep your existing test keys and rotating encryption
keyring. Ordinary webhook reconciliation does not itself initiate a create POST.
