# Payluk completion checklist

The five agreed items are fixed. Progress within an item does not create a new
numbered item. An unfinished item remains in progress; provider blockers are
reported explicitly. Status: 17 November 2026. Buyer payments remain disabled.

| Item | Agreed scope | Status | Acceptance / blocker |
| --- | --- | --- | --- |
| 1 | Settlement-change polling for already-verified payments | Complete — implementation and automated validation | Both polling paths and their shared safeguards passed the combined 100-check suite and final 25-case polling recheck, including original-charge correlation, adverse states, freshness, durable recovery, review fences and retained evidence. Actual provider lifecycle acceptance remains item 5. |
| 2 | Bank refund verification and execution | Pending | Confirm buyer-credit/bank correlation, exact refund/fee/delivery amounts, partial-item/quantity semantics; implement duplicate-safe execution and unknown-outcome recovery. |
| 3 | Seller release, commission collection and withdrawals | Pending | Receipt-controlled release, commission/waiver accounting and collection, merchant attribution/KYC, verified bank withdrawals, failure/reversal recovery and reconciliation. |
| 4 | Provider confirmation of partial refunds, fees and custody/release rules | Pending — provider confirmation required | Accept explicit partner support for the agreed financial rules, including custody, item-level holds, receipt/dispute timing and account capacity. Do not silently change product requirements. |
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
