# T-05 agreed return arrangements and receipt window

This document records the first arrangement slice. The ongoing financial,
policy and reviewed-phase extension is tracked in
[refund coordination](refund-coordination.md); its remaining local work is
explicit and it does not activate live providers.

This slice implements physical return conditions, not refund payment. Provider
activation remains deferred. Merchant policy snapshots, bank verification,
refund instruction/reconciliation and settlement/stock effects remain local T-05
work. The generic case discussion never collects bank details.

## Participant contract

Case detail includes `return_flow` alongside `return_readiness`. Only the buyer,
current store owner or separately authorized staff can read private instructions.
The full original affected quantities and their purchased names are retained.
Instructions and seller problem notes use rotating authenticated encryption,
bound to the store/buyer/order/case/event/kind/actor. They do not enter public
catalog storage, carrier metadata, job envelopes or Marts prompts.

The store owner proposes return location and instructions for **all currently
return-required case quantities**. For these problematic-goods cases the owner
must acknowledge seller/responsible-provider-paid return delivery; the buyer
cannot be charged. The buyer explicitly reviews and accepts the latest proposal.
New case activity makes an unaccepted proposal stale. The owner can replace a
proposal before acceptance; accepted instructions cannot be silently changed.
Each action pins the opaque `return_flow.version` and immutable command fingerprint.
A canonical retry returns current state, even after intervening activity, without
creating a second agreement or response. The UI freezes the original command
and reviewed details while a response is uncertain and locks competing actions.

No return arrangements can be proposed/accepted while outcome review, accepted
new evidence or financial shortfall is unresolved. An already accepted physical
arrangement remains usable after later human review if the exact return scope is
unchanged. Existing receipt is preserved; the buyer is never asked to return the
same goods twice. Changed return scope stays pending rather than silently sending
a second parcel. A later return waiver does not erase historical physical facts.

## Authoritative delivery and seller check

`returns.DeliveryAuthority.verify(...)` is an internal server-owned seam and
`DELIVERY_AUTHORITY` defaults to `None`. There is no public delivery-verification
endpoint or client role/flag granting it. A verified proof must bind to the exact
accepted case arrangement and a delivery timestamp after acceptance and no later
than observation. Its verifier checks already authenticated evidence locally;
network calls must not run while the order transaction is locked. Provider references are stored only as digests.

The first **platform-verified observation** starts one original 72-hour seller
confirmation/problem window. The carrier's underlying delivery time is retained
separately; late evidence cannot retroactively consume the seller's three days.
Retries, messages, photos, repeated proofs and delayed workers cannot restart
this clock. Public DTOs expose readable dates, not evidence references or IDs.

The owner can explicitly confirm that the expected returned items and quantities
were received and checked, even without a carrier event. This records the
recipient's direct receipt and satisfies the physical condition without inventing
a carrier proof/deadline. The owner can instead report a bounded, private problem;
that holds progress pending further resolution. A problem must precede the exact
verified deadline. Competing receipt/problem commands serialize on the order lock,
so one cannot overwrite the other. Actual receipt can still be recorded during
outcome review; it does not bypass that review or authorize money movement.

On an unanswered verified deadline, reads project the return condition as satisfied
at the original instant. The durable `commerce.return.confirmation_due` handler
appends one elapsed-window audit record; late/repeated work cannot select a winner,
ignore an existing problem or send money. Automatic **refund instruction and
execution** remain the next T-05 financial-orchestration work. This slice does not
claim that a satisfied condition is already an automatic bank refund.

## Database and browser controls

Migration `t05a20261029a` guards paid ownership, monotonic sequence/time, current
outcome/source and exact quantities, participant roles, encrypted private text,
accepted target scope, a single delivery clock and seller response, and immutable
audit rows. Empty rollback is tested; populated audit cannot be downgraded away.
HTTP writes require browser session and CSRF and return private/no-store responses.
Scheduled envelopes carry IDs only. Telemetry uses finite action/delivery/deadline
operation labels and never logs instructions, notes or delivery evidence.

The approved after-sales card shows exact named goods, buyer acceptance, original
verified dates, seller receipt/problem check and truthful pending refund state.
No mock tracking success, bank form, money movement or stock restoration is shown.
