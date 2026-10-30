# T-05 return/refund readiness — first slice

This records the original readiness slice. Later return arrangements are covered
in [return-arrangements.md](return-arrangements.md), and current refund/policy
implementation and remaining local work in
[refund-coordination.md](refund-coordination.md). Pending rows below describe
the first slice rather than the current implementation state.

The authorized case-detail response now includes `return_readiness`. The buyer
and current store owner see the same server-derived outcome and exact named case
quantities. No separate public endpoint or client-supplied outcome is introduced.
List cards remain small; the projection is included only in authorized details.

A proposal alone is insufficient. An accepted mutual agreement supplies its
outcome until a fresh support request blocks progress. A human decision takes
precedence over earlier agreements and remains provisional throughout its
original 48-hour review window. Pending/accepted new-evidence reviews continue
to block progress after that deadline; rejection preserves the original deadline.
Reads use the actual current clock, independently of late background workers.
Missing/inconsistent item outcomes and financial hold shortfalls fail closed.

Once the outcome is ready, each affected quantity is shown as return arrangements
pending, return waived/refund processing pending, or keep/no refund agreed.
`outcome_ready` means the outcome's review prerequisite is satisfied. It is **not**
a parcel instruction, bank/refund authorization or proof of completed settlement.
No private bank field/form is exposed. Return receipt and seller deadline remain
null until authoritative return evidence exists. No refund amount, credit, stock
restoration or release is invented; T-04 holds remain unchanged.

The view reuses approved after-sales case cards, theme tokens, named item labels
and clear pending states. It has no misleading disabled or placeholder success
actions. Participants are told to keep items until return arrangements are
confirmed and to keep bank details out of case chat.

## Follow-up: physical return lifecycle

[Agreed return arrangements and receipt](return-arrangements.md) now extend this
initial projection. Case detail includes private instructions/acceptance, immutable
verified receipt, seller check/problem and the original three-day deadline. Readiness
retains actual return dates and reflects the current physical stage. No refund is
executed by that lifecycle. The initial validation report remains historical.

## Remaining local T-05 work

1. Merchant change-of-mind policy settings and immutable pre-purchase snapshots,
   separate from faulty/misdescribed-goods remedies and food-specific eligibility.
2. Connect authenticated carrier delivery proof to the implemented return seam;
   handle changed accepted return scope and resolution of seller-reported return
   problems through explicit human/versioned contracts. Notifications need E-05.
3. Refund amount/commission/delivery/fee allocation on exact affected quantities,
   secure verified bank/name confirmation and pinned refund intents, uncertain
   outcome reconciliation and verified settlement coverage/stock outcomes.
4. Approved buyer/merchant operational controls and full browser recovery tests
   for each implemented lifecycle transition.

These are unfinished local implementation, not provider-blocked placeholders.
Custody/carrier adapters and their signed live evidence remain separately deferred
by the user. E-04 staff authority and E-05 external delivery remain named module
dependencies. Neither a user-uploaded photo nor an arbitrary staff-looking request
can manufacture verified return receipt or bank settlement.

## Current T-05 implementation map

| Capability | Current state |
| --- | --- |
| Exact outcome/readiness projection | Implemented; E-T05-001 |
| Seller-paid instructions and explicit buyer acceptance | Implemented; immutable private scope and safe retry |
| Verified carrier return receipt | Guarded internal seam implemented; actual adapter pending onboarding |
| Direct seller receipt/problem check | Implemented with ownership, acknowledgement and concurrency guards |
| Original three-day return window | Implemented condition projection and durable audit; no refund payment claim |
| Later same-scope human review | Existing accepted instructions/receipt retained; review gates preserved |
| Changed accepted scope / seller return-problem resolution | Explicit follow-up implementation required |
| Merchant change-of-mind and food policy snapshots | Pending implementation |
| Exact refund/commission/delivery/provider-fee quote and intent | Pending implementation |
| Secure verified bank-name confirmation | Pending implementation and actual provider acceptance |
| Automatic refund instruction, timeout recovery and settlement | Pending implementation; return-condition maturity alone does not execute it |
| Eligible stock restoration | Pending verified outcome/stock policy implementation |
