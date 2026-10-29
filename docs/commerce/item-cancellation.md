# T-04 first slice: pre-dispatch item cancellation

This is an in-progress T-04 slice, not completion of cancellation, disputes or
refund execution. It implements CAN-02/03/04's initial request and wait paths.

A buyer selects exact paid item quantities and a reason, then chooses cancel now
or wait for the seller. Waiting ends 24 elapsed hours after the original request;
the buyer can end it sooner. A seller reply cannot veto cancellation or reset the
clock. Reads enforce expiry even if the deadline worker is delayed; the durable
worker records one immutable expiry decision. A cancellation result is
`refund_pending`, never `refunded`. The paid order stays paid until authoritative
later financial/quantity outcomes exist.

Requests, selected quantities and decisions are immutable. Ownership, verified
paid allocation, payment recovery, physical quantity conversion and remaining
uncancelled scope are rechecked under the existing order-first lock. Dispatch,
handover and cancellation use the same order serialization. Committed command
replay precedes stage/time checks; changed command bodies conflict. The API never
accepts seller/buyer role claims, deadlines or money amounts from the request.

The final remaining shipment excludes canceled quantities. The merchant reviews
an immutable exact packing scope; later quantity changes require another packing
check. Handover records only the quantities actually included. An unresolved
seller-response wait permits packing but blocks final dispatch/pickup until the
request resolves, because multiple shipments/separate handover windows remain an
open policy. Disputes hold money without silently changing the physical parcel.

The request itself is durable and visible on buyer and merchant order details and
attention queues. External push/email/WhatsApp delivery and delivery evidence
remain E-05 work. No unknown notification job is enqueued. Neither request,
early cancellation nor expiry moves ledger balances, refunds payment, restores
stock or claims a provider outcome. T-05 owns authoritative refund/stock outcomes.
Reasons should not contain bank details; refund details belong in a secure form.

Buyer controls retain the complete command after an uncertain response and retry
the same UUID/body. Definitive rejection refreshes eligibility; refresh failure
after an accepted write never falsely claims the write failed. Paid orders are
not labelled completed merely because payment or physical handover occurred.

## Revised prices and disputes

The price-only revised-deal flow is now implemented: the seller proposes a lower
price for the original paid lines and full original quantities; the buyer reviews
and explicitly accepts. Replacements, quantity and delivery changes are excluded.
Acceptance ends the cancellation pause, records an immutable commercial target,
and leaves the price difference refund pending. It does not execute a refund or
rewrite settled ledger entries. See [revised deals](revised-deals.md).

Formal item complaints, exact scoped holds, private discussion, immediate support
requests and the original 48-hour escalation clock are also implemented.
See [item disputes](item-disputes.md).

## Completion and remaining acceptance

Human decision/review clocks, local release quantity coverage and exact remaining
packing are now implemented. See [the completion matrix](t04-provider-independent-completion.md).
T-05 owns actual refund/return/stock execution; E-04 supplies staff authorization
and its workspace; E-05 supplies notifications. Provider activation remains
user-deferred. Post-dispatch cancellation and multiple shipment/handover policies
remain explicitly open; document/video evidence is unsupported.
