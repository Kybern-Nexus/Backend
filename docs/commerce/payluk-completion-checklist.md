# Payluk completion checklist

The five agreed items are fixed. Progress within an item does not create a new
numbered item. An unfinished item remains in progress; provider blockers are
reported explicitly. Status: 18 November 2026. Buyer payments remain disabled.

| Item | Agreed scope | Status | Acceptance / blocker |
| --- | --- | --- | --- |
| 1 | Settlement-change polling for already-verified payments | Complete — implementation and automated validation | Both polling paths and their shared safeguards passed the combined 100-check suite and final 25-case polling recheck, including original-charge correlation, adverse states, freshness, durable recovery, review fences and retained evidence. Actual provider lifecycle acceptance remains item 5. |
| 2 | Refund verification and execution, with separately requested bank withdrawals | Implemented for supported staging scope — credit remediation complete; partner acceptance deferred | Full held-escrow refund workers, canonical wallet credits/accounting, bank verification, dynamic fee consent, reservations, submit-once withdrawal/recovery, late reversal monitoring and buyer UI are implemented. New disclosed voluntary refunds retain original fees and already-collected commission with exact buyer consent. Protected seller-fault and legacy refunds retain full entitlements; any original-fee shortfall remains owed. Optional same-store credit is implemented with exact consent, atomic reservation, canonical payment consumption, refund restoration and real-API browser acceptance. The ₦800 example remains correctly below the configured escrow minimum; the buyer must change the basket or leave credit unused. Exact monetary supplement execution remains unavailable pending the partner contract under item 4; the debt remains owed. See [credit decision and implementation requirements](refund-store-credit.md). Partial/released-escrow and finality contract acceptance remain item 4; actual provider-backed lifecycle acceptance remains item 5. See [wallet scope](payluk-buyer-wallet.md). |
| 3 | Seller release, commission collection and withdrawals | Blocked — available local work rounded off; Payluk contract response required | Original sealed sale, seller identity, receipt/dispute/refund coverage, changed release intents and known canonical reviews are checked without moving money. Strict narrow seller-credit evidence is separate from financial authority. Merchant profile consent and encrypted bank resolution/ownership confirmation are implemented; these do not approve KYC or enable withdrawals. See [bank setup](payluk-seller-bank-setup.md). Merchant proceeds now show cash and credit still owed to buyers; unresolved cash refunds fence payout requests and pre-submission claims. See [refund obligations](seller-refund-obligations.md). Fresh canonical merchant commission receipts can now be reconciled against the locked sale and retained as encrypted immutable evidence; mismatches/reversals open financial review. See [commission reconciliation](payluk-commission-reconciliation.md). Verified known commission updates now run through durable jobs and catch-up, with payout/refund safety checks before application; see [update handling](payluk-commission-updates.md). Bound commission receipts also have durable, budgeted missing-webhook polling with persisted freshness/review fences; see [polling scope](payluk-commission-polling.md). Actual release, exact commission routing/collection initiation, verified seller payouts and recovery integration remain unimplemented. See [the closeout and exact acceptance handoff](payluk-item-3-closeout.md). See [implementation and contract gap](payluk-seller-settlement-contract.md). |
| 4 | Provider confirmation of partial refunds, fees and custody/release rules | Awaiting Payluk response — clarification email sent by owner | Accept explicit partner support for the agreed financial rules, including custody, item-level holds, receipt/dispute timing and account capacity. Do not silently change product requirements. |
| 5 | Buyer checkout and full provider-backed lifecycle testing | Pending | Consent/onboarding and approved checkout UI with real contracts; exercise funding, duplicates, disputes, refunds, seller settlement and withdrawals against actual provider responses, with operational/security acceptance before enablement. |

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
