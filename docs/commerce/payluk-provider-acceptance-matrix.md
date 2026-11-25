# Payluk item 4 — provider acceptance matrix

Prepared 18 November 2026. Current evidence audit: 25 November 2026. The owner's report of
Payluk's bank-only merchant-customer requirement establishes the approved launch
verification policy (PLK-10). This records an owner-reported meeting answer,
not a signed provider contract. Other rows are audited below against their actual
evidence; no adjacent requirement is certified by the PLK-10 answer.

Item 4 establishes whether the partner contract fits the agreed product. It does
not implement remaining item 3 capability work or prove item 5's real lifecycle.
The controlling commercial policy is [launch policy](../product/launch-commercial-policy.md);
remaining integration work is [item 3 closeout](payluk-item-3-closeout.md).

## Matrix

Rows record available evidence and the remaining requirement separately.
`documentation_describes` means an API description exists; it does not mean a
written operating contract or the complete MartsPlaza requirement is accepted.
The earlier blanket acceptance labels on PLK-01–06 were not supported by a scoped
contract/signoff record and are corrected to `pending_resolution`. PLK-10 retains
its explicit owner-reported, owner-approved scope. Other unanswered rows stay open.

| ID | Area / MartsPlaza requirement | Required provider evidence | Status / acceptance | Unblocks |
| --- | --- | --- | --- | --- |
| PLK-01 | Payluk holds buyer/refund/seller funds; MartsPlaza does not receive customer funds into its own bank account. Separate actual company commission from customer money. | Provider wallet APIs describe custody; obtain the written funds-flow/account structure and distinguish customer funds, company commission and delivery liability. | documentation_describes / pending_resolution | Custody decision, release and launch |
| PLK-02 | Separate buyer and merchant customer balances/authority, including a merchant who also shops; do not confuse customer wallets with MartsPlaza's company wallet. | Customer-scoped requests are documented and bound locally. Confirm separate buyer/seller authority and balance treatment when one merchant also shops; customer scoping alone does not prove role-separated wallets. | documentation_describes / pending_resolution | Customer binding and payout/refund adapters |
| PLK-03 | Release only on satisfactory receipt or eligibility three days after verified delivery/pickup; disputed quantities remain held. Prevent independent early seller claims. | Standard confirmation releases the entire escrow. The documented seller-claim window is delivery-window + 24h; this is not the approved three-day-after-verified-receipt rule. Confirm enforceable claim/custody control; the corrected adapter has no seller-claim fallback. | documentation_describes / pending_resolution | Seller release adapter |
| PLK-04 | Item/quantity holds and partial release/refunds without unnecessarily holding every item. | A SPLIT amount endpoint is described; demonstrate actual item/quantity isolation and partial/released-escrow funding. The current standard-release adapter rejects partial scope. | documentation_describes / pending_resolution | Item-level release/refund integration |
| PLK-05 | Exact 5% of agreed merchandise before promotion, excluding delivery; eligible waitlist merchant's first 30 days waived; historic locked terms preserved. | Local 5%/waiver accounting and receipt reconciliation exist. Confirm exact per-sale company collection, pre-promotion basis, provider-side waiver/rebate and delivery separation; ledger recognition does not execute collection. | documentation_describes / pending_resolution | Commission routing/collection initiation |
| PLK-06 | Distinguish provider-only charges, company commission, merchant net, delivery and tax; unknown costs cannot become zero. | Public fee descriptions and actual quote/read schemas are available. Confirm exact provider-only fee, company commission, delivery and tax composition/refundability; unknown components cannot be assumed zero. | documentation_describes / pending_resolution | Checkout and settlement mappings |
| PLK-07 | Approved refunds credit a provider-held buyer wallet; wallet credit is not bank receipt. Cancellation before dispatch returns the canceled delivery share. | Full held-escrow refund sequence, exact principal/fee/delivery credit fields, customer correlation, account balance and refund ownership contracts. | awaiting_reply / not_assessed | Existing refund-path partner acceptance |
| PLK-08 | Partial refunds and refunds after release; seller-fault buyers retain full approved entitlement even when replacement is declined. | Supported funding/return sequence after release, seller-balance insufficiency behaviour, item/quantity allocations and exact original-fee top-ups. | awaiting_reply / not_assessed | Deferred refund/recovery paths |
| PLK-09 | Preserve small owed balances. Bank minimum, standard escrow minimum and wallet-transfer minimum are distinct. Optional store credit is not wallet cash. | Exact minima/units, below-minimum supplement mechanism, aggregation/adjustment options and whether mixed credit/cash can produce a supported checkout. | awaiting_reply / not_assessed | Small protected-refund cash supplement and checkout limits |
| PLK-10 | Owner-reported Payluk meeting confirmation, 2026-11-24: Payluk requires bank-account resolution only and neither requires nor supplies additional merchant-customer KYC. MartsPlaza owns any additional risk-based identity checks; business/CAC verification is later scope. | Current resolved/confirmed bank evidence and the versioned launch payout policy; no fabricated identity/business verification. Written confirmation and commercial/data responsibilities remain separately tracked. | owner_reported_confirmed / accepted | Bank-only launch eligibility; no blanket document gate |
| PLK-11 | Independently requested withdrawals, confirmed beneficiary and exact fresh fee consent; minimum bank net plus enough funds for the fee. | Quote/intent/execution schemas, limits, VAT, gross debit versus bank net, expiry and beneficiary matching. State which calls reserve/debit funds and which only quote. | awaiting_reply / not_assessed | Seller payout API/adapter and bank acceptance |
| PLK-12 | Submit once, recover uncertainty by lookup, prevent duplicate transfer/collection; reconcile failures and reversals. | Idempotency guarantees/reference scope, supported lookup keys, unknown/not-found semantics, retry constraints, refund of failed-transfer fees and reversal evidence. | awaiting_reply / not_assessed | Durable release/payout execution mappings |
| PLK-13 | Signed notifications plus authoritative scoped reads; merchant/customer/order legs must correlate. An accepted request or wallet balance is not proof of bank credit. | Event catalogue, signature/retry/order rules, stable resource IDs, canonical lookup schemas, timestamp meanings and exact states/fields proving wallet receipt, company collection and final bank outcome. | awaiting_reply / not_assessed | Canonical adapters and item 5 evidence |
| PLK-14 | Monitoring/backpressure must fit actual quota and financial finality; missing webhooks must be recoverable. | Production/test rate and account-capacity limits, recommended polling/batch/statement APIs, consistency windows, reversal horizon/finality and operational outage/escalation support. | awaiting_reply / not_assessed | Monitoring configuration and launch capacity |
| PLK-15 | Voluntary refunds retain actual non-refundable original charges and only already-collected commission after exact consent. Protected seller-fault fees remain seller-funded. | Refundability of each fee/commission leg, exact funding/debit routes, fee reversals, contractual ability to retain these charges and how historical transactions are represented. | awaiting_reply / not_assessed | Refund fee-policy partner acceptance |
| PLK-16 | Private evidence, limited sharing and clear processor/operating responsibilities; no assumed test/live equivalence. | Required commercial/data terms, relevant retention/export/rights responsibilities, verification-data handling, key/IP controls, test/live differences and support process. | awaiting_reply / not_assessed | Provider agreement and launch operating contract |

## Existing evidence to use, without overstating it

The starting references are [seller settlement contract gaps](payluk-seller-settlement-contract.md),
[buyer wallet scope](payluk-buyer-wallet.md), [refund funding questions](payluk-bank-refund-provider-questions.md),
[merchant bank setup](payluk-seller-bank-setup.md), and the recorded
[commission polling implementation](payluk-commission-polling.md).
They distinguish limited sandbox observations/public descriptions from local
synthetic tests and unconfirmed partner capabilities. These inputs should help
make follow-ups precise; they do not upgrade any matrix row to accepted.
The separate refund support draft is historical draft material, not proof that
its exact text was included in the owner's email.

## Evidence and acceptance rules

Capability states:

- `owner_reported_confirmed`: the product owner reported a specific provider answer and approved its scoped product policy; written confirmation is not implied.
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
| Protected seller-fault ₦10,000 refund, provider credits ₦9,800 | Buyer remains owed ₦200 by the seller. Confirm the exact cash funding route; optional buyer-elected same-store credit is an application remedy, not evidence of that transfer. |
| ₦10,000 clothes + ₦5,000 shoes, delivery ₦1,500; shoes wrong | Protected approved shoes refund includes their ₦500 delivery share: ₦5,500 entitlement. Confirm partial financial execution; this does not presume a carrier refunds its booking. |
| ₦1,000 goods minus ₦200 accepted store credit | ₦800 cash is below the current observed standard-escrow minimum. Obtain the supported minimum/alternative; never silently round or pretend checkout succeeded. |
| Buyer requests ₦1,000 reaching their bank | Show fresh quoted fee/VAT, total wallet debit and bank net before consent. The quote/intent is not proof of bank receipt; small balances remain owed/held until a supported withdrawal is possible. |
| Release, withdrawal or collection call times out | Persist uncertainty, lookup the original operation, reconcile exact parties/amounts and never blindly submit another financial instruction. |

## Item 4 completion boundary

Item 4 can be accepted when the applicable launch rows have adequate written
partner evidence, reviewed API mappings and resolved incompatibilities against
the agreed requirements. Any necessary sandbox clarification is separately
recorded. The provider agreement can be established before implementing all item
3 adapters; the full real lifecycle/bank acceptance remains item 5. Conversely,
item 4 acceptance does not make those unfinished adapters implemented or enable
production by itself.

**Current outcome:** preparation complete; provider response and acceptance are
pending. No status row is upgraded by creating this matrix.
