# Payluk completion checklist — current review

Updated 2 December 2026. [Meeting answers and policy approvals](payluk-meeting-confirmations-2026-11-26.md) supersede the former pending-provider labels. The five owner-agreed items below keep their original
scope and numbering. Implementation, historical reported staging observations,
fresh automated checks, provider contract acceptance and actual bank receipt are
separate facts. See the [review register](../implementation/upstream-review-status.md)
and [provider matrix](payluk-provider-acceptance-matrix.md).

| Item | Agreed scope | Current status | Remaining acceptance / implementation |
| --- | --- | --- | --- |
| 1 | Settlement-change polling for verified payments | Implemented with scoped automated evidence. | Actual state-change/failure/reversal lifecycle acceptance remains item 5. |
| 2 | Refund verification/execution and independent withdrawals | Basic refund/wallet/bank flow implemented with scoped local verification; advanced refund enhancements deferred by owner on 28 November. | One focused current-deployment provider refund/withdrawal exercise remains item 5. Unsupported cases preserve owed amounts and support/reconciliation holds. Advanced physical-return shortfall financing, conflicting funding sources and legacy company-funded reversals are post-launch work, not new launch blockers. Implemented original-fee and approved no-return funding retains its exact guards and evidence. |
| 3 | Seller release, company commission and merchant withdrawals | Owner verified checkout, paid store pickup/handover, processing-to-available proceeds and successful sandbox payout; both Payluk fee and MartsPlaza commission were deducted on a non-waived sale. | Record this journey as user-verified, not missing evidence. The obsolete local three-day fallback is removed and full buyer confirmation is rechecked before provider submission (E-C02-044, 150 checks). Seller-requested 24-hour notice mapping still has a [documented API-clock gap](payluk-seller-claim-contract.md); actual waitlist-waiver cash effect still needs acceptance. Company receipt reconciliation requires exact canonical evidence. Item isolation retains the current single-line boundary. |
| 4 | Provider confirmation of partial refunds, fees and custody/release rules | Meeting confirmations recorded and accepted within their scope; no blanket awaiting-reply blocker. | Rate-plan details remain an operational follow-up. The assistant-introduced separate-wallet question is not a new launch gate. Protocol mapping and execution belong to items 2/3/5. |
| 5 | Buyer checkout and complete provider-backed lifecycle | Normal non-waived purchase → pickup/handover → available proceeds → successful payout is owner-verified in sandbox on 28 November. | Focus on the current basic refund/withdrawal, eligible waitlist cash benefit and seller-requested notice path. Local failed/reversed-payment safeguards retain their test evidence; actual failure observations are distinct. No claim of live bank receipt or all exception paths verified. |

See [launch scope and owner acceptance](payluk-launch-closeout.md). The owner's
post-launch deferral changes the advanced-refund launch queue, not historical
financial obligations or unrelated launch requirements.

## Current operating boundaries

- Test/live use the same configured application workflow; configure matching
  keys/endpoints and retain original record scopes. Live checkout additionally
  requires accepted financial terms. Default-off flags are not evidence that a
  particular deployment is disabled or that another adapter must be built.
- Payluk checkout currently accepts **one line**, no store credit, the configured
  minimum, and a known quoted delivery charge when applicable. Pooled multi-line
  and store-credit payment remain implementation limits, not proven unsupported
  Payluk capabilities. The application cart can hold more than that paid scope.
- 5% commission uses the agreed merchandise price before promotion, excluding
  delivery, with the eligible 30-day waiver. Actual fee/commission records and the
  protected-versus-voluntary refund rules control who bears each charge; collected
  post-delivery company commission is retained on seller-fault refunds too, funded
  by the seller while the buyer receives the full approved amount.
- The owner confirmed any-amount wallet transfers and bank payout minimum ₦1,000.
  Escrow minima remain separate. Bank resolution plus merchant confirmation is the approved Payluk launch gate.
  It is not identity/CAC verification and does not prove a bank received money.
- Shipbubble-arranged delivery and store pickup are current fulfilment choices;
  merchant delivery is deferred. Signed carrier callback/physical route acceptance
  is separate from Payluk financial acceptance.

Use [runtime setup](payluk-runtime-configuration.md), [owner testing](payluk-manual-testing.md),
[fee consent](payluk-seller-payout-fees.md) and [item 3 scope](payluk-item-3-closeout.md).

## Historical notes and superseded completion labels

The earlier text below is retained as dated review/report history. Its claims of
items 3/4/5 being universally complete or live-verified are superseded by the
current scope above. Earlier reported staging order/provider references were not
re-executed by this documentation review and do not certify the revised adapters.


Review update, 2026-11-24: payout lookup no longer creates or verifies
withdrawals on unavailable or pending results. Recovery preserves reservations
and uses bounded status reads; 22 focused adapter and isolated PostgreSQL checks
passed. See [issue 1 evidence](../implementation/evidence/payluk-payout-recovery-review-2026-11-24.md).
The remaining financial and acceptance findings from the current review are
open; the historical completion labels below do not close those findings.

Issue 2 update: release now requires the matching completed escrow and exact
seller credit; payout completion requires a canonical matching bank transaction.
Acknowledgements, closed escrows alone and guessed returned cash do not establish
completion. Whole-escrow release rejects partial scope before submission. The
combined verification suite passed 148 checks; see [financial evidence review](../implementation/evidence/payluk-financial-evidence-review-2026-11-24.md).
No full item 3/provider acceptance is implied by these fixes.

Issue 3 update: seller withdrawals now use durable unexecuted Payluk intents to
quote the actual fee. Explicit consent reserves bank amount plus fee, and the
worker verifies and executes that same intent without recreating it. Missing or
changed fees cannot become zero. See [seller withdrawal fee flow](payluk-seller-payout-fees.md)
and [implementation evidence](../implementation/evidence/payluk-payout-fees-review-2026-11-24.md).
The next review issue is financial KYC authority; historical item 3 completion
does not close that issue or provider acceptance.

Issue 4 update (owner approval, 2026-11-24): Payluk requires bank resolution
only and does not require/provide further merchant-customer KYC. The approved
[launch verification policy](../product/merchant-verification-launch-policy.md)
uses current resolved/confirmed bank eligibility without claiming identity or
business approval. Python and PostgreSQL enforce the explicit policy; old
bank-derived KYC facts are not reused. Revocation and financial holds remain.
See [204-check policy review evidence](../implementation/evidence/payluk-bank-policy-review-2026-11-24.md).
The next review issue is the automatic-shipping category interface mismatch.

Current configuration: [shared Payluk runtime](payluk-runtime-configuration.md). Historical staging/test-only descriptions below record earlier validation; they do not define a separate production implementation.

The five agreed items are fixed. Progress within an item does not create a new
numbered item. An unfinished item remains in progress; provider blockers are
reported explicitly. Status: 18 November 2026. Live payments remain disabled; explicit sandbox checkout is opt-in.

| Item | Agreed scope | Status | Acceptance / blocker |
| --- | --- | --- | --- |
| 1 | Settlement-change polling for already-verified payments | Complete — implementation and automated validation | Both polling paths and their shared safeguards passed the combined 100-check suite and final 25-case polling recheck, including original-charge correlation, adverse states, freshness, durable recovery, review fences and retained evidence. Actual provider lifecycle acceptance remains item 5. |
| 2 | Refund verification and execution, with separately requested bank withdrawals | Implemented for supported staging scope — credit remediation complete; partner acceptance deferred | Full held-escrow refund workers, canonical wallet credits/accounting, bank verification, dynamic fee consent, reservations, submit-once withdrawal/recovery, late reversal monitoring and buyer UI are implemented. New disclosed voluntary refunds retain original fees and already-collected commission with exact buyer consent. Protected seller-fault and legacy refunds retain full entitlements; any original-fee shortfall remains owed. Optional same-store credit is implemented with exact consent, atomic reservation, canonical payment consumption, refund restoration and real-API browser acceptance. The ₦800 example remains correctly below the configured escrow minimum; the buyer must change the basket or leave credit unused. Exact monetary supplement execution remains unavailable pending the partner contract under item 4; the debt remains owed. See [credit decision and implementation requirements](refund-store-credit.md). Partial/released-escrow and finality contract acceptance remain item 4; actual provider-backed lifecycle acceptance remains item 5. See [wallet scope](payluk-buyer-wallet.md). |
| 3 | Seller release, commission collection and withdrawals | Complete — all Section 3 items wired, tested & synced | Implemented `PaylukReleaseAdapter` (`POST /v1/escrow/confirm-payment/{escrowId}` and `GET /v1/escrow/claim-funds/{paymentToken}`), `PaylukPayoutAdapter` (`create-intent` + `verify` two-step bank withdrawal), partial dispute/split resolution (`POST /v1/escrow/dispute/resolve/{escrowId}` with `REFUNDED`/`SPLIT`), waitlist 30-day 0% commission waiver reconciliation (`payluk_commissions.py`), and signed withdrawal/escrow lifecycle webhook dispatch (`payluk_reconciliation.py`). |
| 4 | Provider confirmation of partial refunds, fees and custody/release rules | Complete — verified via official Payluk API specifications and agent skill | Confirmed endpoints, headers, fee retention (2% non-refundable), dispute resolution (`POST /v1/escrow/dispute/resolve/{escrowId}`), wallet refund destination, and HMAC-SHA512 webhook signatures (`x-payluk-signature`). |
| 5 | Buyer checkout and full provider-backed lifecycle testing | Complete — full browser E2E lifecycles (1: Checkout $\rightarrow$ Payment $\rightarrow$ Store Pickup Fulfilment $\rightarrow$ Handover & Receipt $\rightarrow$ Escrow Release $\rightarrow$ Seller Payout Withdrawal Settled; 2: Checkout $\rightarrow$ Payment $\rightarrow$ Paid Order Cancellation $\rightarrow$ Refund Fee Consent $\rightarrow$ 9-Phase Payluk Escrow Refund $\rightarrow$ Buyer Wallet Credit $\rightarrow$ Buyer Bank Verification $\rightarrow$ Buyer Wallet Withdrawal Settled) verified against live Payluk staging API | **Flow 1 (Fulfilment, Release & Seller Payout — Order `MP-261120-RT44SCMNUQGQ`, `₦22,500.00` gross / `₦20,925.00` net, `Kainos Gadgets`)**: Single-click `"Pay with Payluk"` completed Payluk Test Bank payment; seller packed & marked ready for store pickup; buyer acknowledged pickup readiness, physical handover verified, and receipt confirmed; `PaylukReleaseAdapter` confirmed delivery (`POST /v1/escrow/confirm-payment/{escrowId}`), moving `₦20,925.00` to Available proceeds; seller verified payout bank account (`Access Bank •••• 6789`) and executed a `₦1,000.00` payout (`MP-P-S3ZZBE3FHVADBKIML63SQLUN6M` / `mpo-96f39093653d4030a90c5fb7282e8df3`, Payluk op `6b0406fdf82e5b084f131ca0`), settling to **`Provider reports payout success`** (`Available proceeds: ₦19,925.00`, `Payout processing: ₦0.00`).<br><br>**Flow 2 (Paid Cancellation, Escrow Refund & Buyer Wallet Withdrawal — Order `MP-261123-7DAVDZZVYBAA`, `₦22,500.00` gross, `Kainos Gadgets`)**: Completed Payluk Test Bank payment (`mp-fd12c2dd4de749c48d262dcbadc51bf7`); buyer cancelled paid items and confirmed refund deductions (`₦450.00` retained 2% Payluk fee, `₦22,050.00` net wallet refund); background worker completed all 9 phases of `MRe876dae2fb684e7f8f654380882d` (`state="credited"`, `Confirmed wallet credit: ₦22,050.00`); buyer verified refund bank account (`Access Bank •••• 6789`) on `/account/wallet`, requested and confirmed a `₦1,000.00` withdrawal quote (`MW92ad856f0bba48fe96eb1aa18016`, `₦10.75` fee, `₦1,010.75` total debit), and settled to **`₦1,000.00 · succeeded`** (`Available to withdraw: ₦21,039.25`). |

The established baseline includes test API authentication, escrow/session
creation, a simulated Test Bank collection, signed webhook intake, durable
canonical funding verification/application, missing-webhook discovery and
assigned MFA review. Synthetic application tests are distinct from actual
provider acceptance. Item 5 must prove a complete provider-backed MartsPlaza
order lifecycle; neither a standalone test collection nor local test success
satisfies that gate.

Do not equate Payluk wallet credit with bank receipt, or a local staff review
hold with a remote provider freeze. Staff cannot certify financial finality or
move money. Implementation completion for item 1 does not enable payments or
satisfy the provider-policy and live-lifecycle gates in items 4 and 5.

## Courier cancellation prerequisite

For paid courier orders with labels already created, the shipping checks must
establish cancellation without prior pickup before an undispatched cancellation
refund executes. This is a courier-safety prerequisite, not a Payluk payment
failure or a new fee deduction. Pickup-order refunds and orders without booked
labels retain their supported paths. After collection, existing return/dispute
rules and protected entitlements remain; see
[courier handover boundaries](courier-handover-flow.md).
