# Payluk provider capability and implementation register

Updated 26 November 2026 from the [owner-reported meeting confirmations](payluk-meeting-confirmations-2026-11-26.md)
and the owner's explicit approval of the 24-hour release process and retained
post-delivery commission. Those scoped confirmations supersede the previous
blanket pending-reply labels. Provider capability, approved policy, application
implementation and executed acceptance remain separate columns of evidence.
A new signed reply is not required merely to recognize the meeting answers.

## Matrix

| ID | Area | Confirmed answer / evidence | Provider-policy disposition | Remaining application work |
| --- | --- | --- | --- | --- |
| PLK-01 | Custody | Payluk holds buyer, refund and seller funds. | owner_reported_confirmed / accepted | Preserve customer money versus actual company revenue accounting. |
| PLK-02 | Buyer/seller roles | Separate remote-wallet question was introduced by the assistant; it was not an unanswered meeting question. | engineering_check / not_a_new_provider_gate | Maintain existing user/role authorization and ledger separation; do not invent a requirement for two provider wallets. |
| PLK-03 | Release control | Buyer confirmation releases proceeds. Otherwise seller requests release on delivered order, Payluk notifies buyer, and its 24-hour no-dispute process applies. Owner adopted this instead of three days. | owner_reported_confirmed / accepted | Implement the requested-notified claim path, exact clock/state mapping and canonical seller-credit booking. Delivery alone is not a local automatic-release trigger. |
| PLK-04 | Item/quantity holds | Item-level disputes/splitting work within one escrow; only disputed money remains held. | owner_reported_confirmed / accepted | Map multi-line/item isolation into provider operations. Current whole-standard-escrow guard is a local implementation limit; a terminal SPLIT response alone is not ongoing custody. |
| PLK-05 | Company commission/waiver | No native eligible waitlist waiver; MartsPlaza implements its own waiver logic. Existing 5% pre-promotion/ex-delivery basis remains. | owner_reported_no_native_waiver / accepted_local_responsibility | Implement actual commission routing and the cash effect of eligible waivers; a zero journal does not itself waive a provider collection. |
| PLK-06 | Charges | Processing fee is non-refundable and charged at payment; withdrawal fee/VAT apply at payout. Collected MartsPlaza commission after delivery is retained. | owner_reported_confirmed / accepted | Version fee timing, canonical allocation and retained commission. Pre-dispatch delivery refund is owner policy; map documented additional-fee refund controls. |
| PLK-07 | Refund destination | Approved refunds go to the provider-held buyer wallet. | owner_reported_confirmed / accepted | Retain exact owned credit verification and separate bank withdrawal consent. |
| PLK-08 | After-release refund funding | MartsPlaza handles funding/recovery internally. | owner_assigned_local_responsibility / accepted | Approved buyer-confirmed post-release cash recovery is implemented with original held/reversible funds plus eligible proceeds, including retained commission at seller cost. Approved no-return withdrawn-proceeds financing has local acceptance; physical-return shortfalls and hard financial holds remain application work; actual transfer acceptance is item 5. Do not reopen a closed escrow. |
| PLK-09 | Minimums | Any amount between wallets; minimum bank payout ₦1,000. Escrow-creation minimum is separately documented. | owner_reported_confirmed / accepted | [Original-fee cash supplements](payluk-refund-funding.md) now accept positive integer kobo, require exact fee consent and exclude duplicate accepted credit. Actual transfer receipts still need item 5 provider acceptance. Do not lower bank/escrow minima by analogy. |
| PLK-10 | Bank-only eligibility | Payluk requires/provides no extra identity/CAC KYC beyond bank resolution, as already recorded. | owner_reported_confirmed / accepted | Preserve current resolved/confirmed bank evidence; business/identity badges remain separate. |
| PLK-11 | Payout fees/reversal | Failed payouts reverse their fees too; fees/VAT arise when payout is initiated. | owner_reported_confirmed / accepted | Gross amount-plus-fee restoration is implemented with 224 local checks (E-C02-039). Actual provider failure/reversal exercises remain item 5. Keep exact quote/consent, canonical correlation and timeout fences. |
| PLK-12 | Idempotency | MartsPlaza must ensure idempotency. | owner_assigned_local_responsibility / accepted | Retain durable write fences, exact references and read-only recovery. No unsupported server-side retry guarantee is assumed. |
| PLK-13 | Events/reconciliation | Owner directed use of published events and canonical verification; official webhook documentation checked 26 November. | documentation_checked / accepted_contract | Signature verification, durable intake, scoped canonical reads and later reversals remain required; acceptance of new paths is separate. |
| PLK-14 | Rate/capacity plans | Limits/plans were not confirmed; plan-dependent limits are the owner's hypothesis. | unconfirmed / operational_followup | Keep configurable pacing and server backoff; confirm actual account limits for capacity testing. This does not reopen confirmed custody/refund capabilities. |
| PLK-15 | Refund charges/funding | MartsPlaza owns this. Collected company commission remains retained on seller-fault refunds too; seller covers it so the buyer receives full approved entitlement. | owner_confirmed_policy / accepted | Implement new versioned seller-funded retention, exact consent and funding/recovery while honoring historical paid terms. |
| PLK-16 | Additional requirements | No additional requirements reported in response to the go-live/operations question. | owner_reported_none_additional / accepted_scope | Do not invent extra marketplace onboarding. Ordinary platform privacy/security/operations readiness remains in its existing release gates. |

The capability response for fixed checklist item 4 is recorded. Rate-plan details
remain an operational follow-up. New provider questions should identify an actual
contradiction or missing API mapping, not reopen answers already supplied here.
This register does not mark unfinished application paths or bank outcomes verified.

## Existing evidence to use, without overstating it

The starting references are [seller settlement contract gaps](payluk-seller-settlement-contract.md),
[buyer wallet scope](payluk-buyer-wallet.md), [refund funding questions](payluk-bank-refund-provider-questions.md),
[merchant bank setup](payluk-seller-bank-setup.md), and the recorded
[commission polling implementation](payluk-commission-polling.md).
They distinguish limited sandbox observations/public descriptions from local
synthetic tests and unconfirmed partner capabilities. These inputs retain their historical scope. The owner confirmations above now
close the answered capability/policy questions; their application execution still
needs the corresponding evidence.
The separate refund support draft is historical draft material, not proof that
its exact text was included in the owner's email.

## Evidence and acceptance rules

Capability states:

- `owner_reported_confirmed`: the product owner reported a specific provider answer; accepted within its recorded scope without requiring another written reply.
- `owner_assigned_local_responsibility`: the provider answer assigns work to MartsPlaza; track it as implementation rather than a missing provider feature.
- `owner_confirmed_policy`: the product owner explicitly selected the product behavior.
- `documentation_checked`: the published protocol was inspected; runtime execution is still separate.
- `documentation_describes`: a referenced public API description informs implementation; policy/contract fit remains unresolved.
- `awaiting_reply`: no answer has been recorded.
- `clarification_needed`: vague/partial answer, contradictory evidence or missing schema.
- `documented_supported`: written provider confirmation plus referenced API/contract details.
- `sandbox_verified`: a scoped sandbox observation also demonstrates the stated behaviour.
- `documented_unsupported`: explicit provider evidence establishes the limitation. Missing public documentation alone is not proof of this state.

MartsPlaza acceptance is separate: `not_assessed`, `pending_resolution`, or
`accepted`. For each proposed acceptance, record the original provider evidence,
endpoint/version/environment, interpretation against the controlling policy,
limitations, responsible reviewer/role and date. Link sanitized test evidence
where needed to resolve ambiguity. Never paste credentials, identity numbers,
bank details or customer payloads into this repository.

A broad “yes, we support marketplaces” or an undocumented SDK flag does not
confirm all rows. Do not invent requests or infer production behaviour from a
local mock, a sandbox intent, one successful collection or an aggregate balance.
Routine engineering choices can proceed within approved requirements. A provider
limitation that changes fees, custody, release timing, merchant admission or
buyer protection needs an explicit product decision; it is not resolved by
silently weakening the requirement.

Use the [response worksheet](payluk-provider-response-template.md) for each row.
A product change must identify the precise requirement and affected item 3/5
acceptance, with owner direction recorded. Disabling a necessary launch feature
does not itself complete the original provider requirement.

## Worked contract checks

These are expected product outcomes, not Payluk confirmations. Fees below are
illustrative unless an actual provider quote is cited; every amount uses exact
kobo and the original paid-sale terms.

| Case | Expected outcome to ask Payluk to support |
| --- | --- |
| Normal ₦10,000 merchandise sale; no promotion/delivery; provider-only fee quoted as ₦200 | Company commission ₦500; seller entitlement ₦9,300 before an independently quoted withdrawal. |
| Listed ₦10,000, agreed ₦9,000, merchant promotion ₦1,000; provider-only fee quoted as ₦160 | Buyer pays ₦8,000 merchandise; commission ₦450; seller entitlement ₦7,390. Delivery and tax, if any, remain separate. |
| Same discounted sale during eligible merchant waiver | Commission ₦0; seller entitlement ₦7,840 using the same illustrative ₦160 provider charge. A global account rate must not charge other merchants incorrectly. |
| Voluntary ₦10,000 refund with original non-refundable provider fee ₦200 | Wallet net ₦9,800 before commission collection; ₦9,300 if ₦500 company commission was actually collected and retained under the disclosed policy. No universal percentage replaces actual allocations. |
| Protected seller-fault ₦10,000 refund before company commission collection, provider credits ₦9,800 | Seller owes ₦200; any-amount wallet transfers are confirmed. Implement and verify the seller-funded cash supplement; preserve any already accepted credit without paying twice. |
| ₦10,000 clothes + ₦5,000 shoes, delivery ₦1,500; shoes wrong | Protected approved shoes refund includes their ₦500 delivery share: ₦5,500 entitlement. Confirm partial financial execution; this does not presume a carrier refunds its booking. |
| ₦1,000 goods minus ₦200 accepted store credit | ₦800 cash is below the current observed standard-escrow minimum. Escrow creation remains a separate constraint; never silently round or pretend the currently rejected mixed checkout succeeded. |
| Buyer requests ₦1,000 reaching their bank | Show fresh quoted fee/VAT, total wallet debit and bank net before consent. The quote/intent is not proof of bank receipt; small balances remain owed/held until a supported withdrawal is possible. |
| Release, withdrawal or collection call times out | Persist uncertainty, lookup the original operation, reconcile exact parties/amounts and never blindly submit another financial instruction. |

## Item 4 completion boundary

Item 4 capability questions are answered by the scoped owner-reported meeting
record, explicit policy approvals and referenced protocol documentation above.
Do not require a new signed reply to acknowledge those answers. Implementation
and acceptance of the revised API mappings remain separate. Any necessary sandbox clarification is separately
recorded. The provider agreement can be established before implementing all item
3 adapters; the full real lifecycle/bank acceptance remains item 5. Conversely,
item 4 acceptance does not make those unfinished adapters implemented or enable
production by itself.

**Current outcome:** the owner's capability answers and policy decisions are
recorded and accepted within their scope. Rate-plan details remain operational
follow-up. The changed application paths still need implementation and execution
evidence; they are no longer described as awaiting the same provider answers.

For the latest release/commission amendment and exact answer-to-work mapping, use [the 26 November record](payluk-meeting-confirmations-2026-11-26.md). Historical worked examples retain their paid terms; new seller-fault refunds also keep collected company commission and charge that cost to the seller.

## Launch acceptance update — 28 November 2026

The owner reports a successful non-waived sandbox purchase, pickup/handover,
release to seller available proceeds and payout with both provider and MartsPlaza
commission deductions. This is accepted user-verified normal-flow evidence, not
live bank receipt or an independent company receipt. See [launch scope](payluk-launch-closeout.md)
and E-C02-043. Do not keep describing this entire journey as unverified.
Advanced refund recovery is owner-deferred post-launch. Remaining targeted
acceptance covers the current basic refund/withdrawal, actual eligible waitlist
cash benefit and the seller-requested notification/24-hour release mapping;
existing item-isolation/checkout boundaries remain explicit.
