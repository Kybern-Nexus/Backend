# Payluk meeting confirmations and owner decisions

Recorded 26 November 2026 from the product owner's answers in this conversation.
This is an owner-reported account of the Payluk meeting; its meeting date and
representative names were not supplied here. The owner additionally approved the
24-hour release policy and seller-funded retained commission below. These answers
are accepted scoped provider/product evidence; no new signed reply is required
to recognize them. They are separate from executing the revised application flow.

## Answer register

| Question | Answer recorded | Disposition |
| --- | --- | --- |
| 1 — custody | Payluk holds the money. | Confirmed; MartsPlaza does not hold customer balances in its own bank account. |
| 2 — merchant who also buys | This was a new question introduced by the assistant, not an unanswered meeting question. | Withdrawn as a provider acceptance blocker. Existing per-user/role ledger and authorization remain an engineering concern; no new requirement for separate remote wallets is imposed. |
| 3 — release | Buyer receipt confirmation releases seller funds. Otherwise the seller requests release for a delivered order; Payluk notifies the buyer to confirm within 24 hours, then releases if the buyer remains silent without dispute. No unconditional automatic release solely from delivery. | Confirmed. Owner explicitly adopted this process instead of MartsPlaza's earlier three-day rule. |
| 4 — item disputes | Item-level disputes are supported within the existing escrow using splitting; only disputed-item money stays held. | Capability confirmed. Map and test it in the application; do not label it unsupported or require a new escrow merely because the current adapter is whole-standard-escrow only. |
| 5 — waitlist waiver | Payluk does not provide MartsPlaza's eligible-merchant waiver. MartsPlaza must implement its own waiver logic. | Owner-approved local responsibility. The actual merchant benefit must reach their funds; a zero local commission journal alone is not a cash waiver. Payluk's own fee is not waived by this decision. |
| 6 — charges | Payluk processing fee is charged at payment and is non-refundable. Withdrawal fee/VAT apply when payout is initiated. MartsPlaza commission is collected after delivery and is non-refundable. | Confirmed fee timing; exact quotes/paid allocations remain authoritative. Delivery-fee refundability was not confirmed as a provider fact; the owner selected refund before dispatch. |
| 7 — held refund destination | Refunds go to the buyer's provider-held wallet. | Confirmed; bank withdrawal is a separate action. |
| 8 — refunds after release | Funding/recovery after seller release is MartsPlaza's responsibility. | Local settlement/funding implementation, not a request for Payluk to reopen a closed escrow. Preserve an owed obligation if seller funds are unavailable. |
| 9 — minimums | Any amount can move between wallets; minimum bank payout is ₦1,000. | Confirmed. The old ₦1,000 wallet-transfer assumption must be removed from the cash-supplement implementation. Escrow-creation minimum remains a separate documented constraint. |
| 10 — failed payout | The payout fee is reversed too when the payout fails. | Confirmed. Restore the correct gross reservation only from scoped canonical failure/reversal evidence; an uncertain request remains uncertain. |
| 11 — idempotency | MartsPlaza must ensure idempotency. | Accepted engineering responsibility. Keep durable submit fences, reference correlation and read-only recovery; do not assume repeated financial POSTs are safe. |
| 12 — notifications | Use the listed Payluk events and verify their results through the API; consult the skill and webhook documentation. | Documentation checked below. No additional meeting question is needed for the published event contract. |
| 13 — limits | Plan-dependent limits were not confirmed; the owner believes different plans may exist. | Operational plan/capacity follow-up, not a confirmed rate or a new blocker for the answered financial capabilities. Continue configurable pacing and server backoff. |
| 14 — refund charges/funding | This is MartsPlaza's responsibility. | Implement the approved fee allocation, funding, consent and recovery rather than waiting for another provider policy answer. |
| 15 — extra requirements | No additional requirements were reported in response to the go-live/operations question. | Do not invent an extra marketplace onboarding requirement. Existing application privacy/security/operations acceptance remains with its own release gates. |

## Explicit owner policy amendments

### Seller-requested 24-hour receipt process

For Payluk orders, explicit buyer receipt confirmation permits release of the
applicable undisputed proceeds. For silence, the delivered order must have a
seller release request and Payluk's buyer notification/24-hour response process.
A delivery timestamp alone must not create a local 24-hour automatic-release
timer. A dispute keeps the affected funds held. Notification failure or missing
timing evidence must not invent an expired response window. Verify provider
claim/release and matching money movement before booking available proceeds.
This seller release request is not a bank withdrawal: release credits seller
proceeds; any later bank payout is separately requested and quoted.

The owner selected **Adopt Payluk's 24-hour process** on 26 November. This replaces
the three-day buyer-silence release rule. It does not change the separate
three-day seller-return confirmation window, seven-day dispatch/pickup deadlines,
offer expiry, or dispute escalation. The installed skill's older delivery-window
claim example is not proof of a notice timestamp; map the actual provider flow
without inventing response fields or silently treating CLAIMED as buyer consent.

### Collected commission and seller fault

The owner selected **Retain it; seller covers it for seller fault**. For the new
policy, actually collected post-delivery MartsPlaza commission is retained on
both voluntary and seller-fault refunds. Seller-fault buyers still receive their
full approved entitlement: the seller funds retained processing fees and company
commission. Never deduct these from a protected buyer's refund or represent a
pending commission as already collected. Waived/uncollected commission is not a
retained charge. Rate, pre-promotion basis and the eligible 30-day waiver remain.

Example with no delivery/promotion/waiver: buyer paid ₦10,000; provider retained
₦200; MartsPlaza collected ₦500; seller received ₦9,300. A protected seller-fault
refund still owes the buyer ₦10,000. The seller covers the ₦700 difference;
MartsPlaza retains the collected ₦500. A disclosed voluntary post-collection
refund may instead return ₦9,300. Use actual locked allocations, not a universal
7% deduction. Undispatched cancellation returns its allocated prepaid delivery;
retained/failed carrier costs must not silently reduce the buyer's approved sum.

Version new purchase/refund disclosures and financial terms. Preserve existing
immutable paid terms, accepted quotes, historical rates and settled refunds;
do not silently rewrite prior contracts or spendable balances.

## Webhook documentation checked 26 November

Sources: [current official webhooks](https://docs.payluk.ng/concepts/webhooks),
installed `.agents/skills/payluk-api` version 1.0.2 and its `references/webhooks.md`.
Current official docs take precedence over drift in the bundled examples.

The documented escrow and payment streams use raw-body HMAC-SHA512 with the
environment key. Events cover escrow lifecycle and settled funding, transfers,
withdrawals, commission and delivery legs, including failures/reversals. Delivery
is best-effort with a ten-second response timeout and up to three exponential
retries. Acknowledge verified intake promptly, process durably, tolerate duplicate
and out-of-order events, and verify scoped canonical outcomes. Do not count the
escrow and payment events for one funding operation twice; later reversals must
still be reconciled. A webhook is not a wallet balance or a new payment authority.

## Remaining application work, not missing meeting answers

- Implement the adopted seller-request/notification/release path and its exact
  canonical state/timing mapping; replace only the superseded release clock.
- Map single-escrow item isolation/split flows into multi-line payment, release
  and refund accounting. A terminal SPLIT response alone must not be represented
  as ongoing custody for unresolved items.
- Execute and reconcile the actual eligible waitlist waiver/commission funding
  strategy; keep it separate from Payluk processing fees and delivery money.
- Implement any-amount seller-to-buyer cash supplements and post-release refund
  funding, including unavailable seller funds and existing accepted-credit
  conservation. Bank payout/escrow minima remain distinct.
- Version collected-commission retention/seller-fault funding and purchase/refund
  copy; verify failed-payout amount-plus-fee restoration with canonical evidence.
- Run focused application and provider-backed tests for changed paths. Retain
  valid unchanged evidence rather than re-running every settled question.

This recording does not change financial runtime, flags or existing money. The
remaining adapter work must be completed and tested before it is labelled verified.

## Tracker effect

DEC-01, DEC-08 and DEC-12 are resolved as provider/product decisions within the
answers above. Their resolution is not a claim of revised runtime execution.
C-02 moves from blanket provider-blocked to active implementation. C-01's local
cart/immutable order-construction scope now satisfies its decision prerequisites
and retains its already passing acceptance evidence; separate paid integration
limits stay with C-02. T-03's changed release criterion and T-05's changed refund
funding criterion are pending, with their prior scoped acceptance retained as
superseded history. Unchanged proof is not discarded or repeated just for labels.

## Recording validation

Tracker/dashboard validation passes for 32 tasks, 14 decisions and 119 mapped
requirements; the dependency graph remains acyclic. The existing release map
validates 62 scenarios/invariants. Edited relative Markdown links and frontend
policy-note formatting pass. These are recording/consistency checks, not new
payment, refund, bank, release or waiver execution. The resulting task states
are 15 verified, 11 implemented, four in progress, zero blocked and two planned.
