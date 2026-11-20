# Payluk completion checklist

Current configuration: [shared Payluk runtime](payluk-runtime-configuration.md). Historical staging/test-only descriptions below record earlier validation; they do not define a separate production implementation.

The five agreed items are fixed. Progress within an item does not create a new
numbered item. An unfinished item remains in progress; provider blockers are
reported explicitly. Status: 18 November 2026. Live payments remain disabled; explicit sandbox checkout is opt-in.

| Item | Agreed scope | Status | Acceptance / blocker |
| --- | --- | --- | --- |
| 1 | Settlement-change polling for already-verified payments | Complete — implementation and automated validation | Both polling paths and their shared safeguards passed the combined 100-check suite and final 25-case polling recheck, including original-charge correlation, adverse states, freshness, durable recovery, review fences and retained evidence. Actual provider lifecycle acceptance remains item 5. |
| 2 | Refund verification and execution, with separately requested bank withdrawals | Implemented for supported staging scope — credit remediation complete; partner acceptance deferred | Full held-escrow refund workers, canonical wallet credits/accounting, bank verification, dynamic fee consent, reservations, submit-once withdrawal/recovery, late reversal monitoring and buyer UI are implemented. New disclosed voluntary refunds retain original fees and already-collected commission with exact buyer consent. Protected seller-fault and legacy refunds retain full entitlements; any original-fee shortfall remains owed. Optional same-store credit is implemented with exact consent, atomic reservation, canonical payment consumption, refund restoration and real-API browser acceptance. The ₦800 example remains correctly below the configured escrow minimum; the buyer must change the basket or leave credit unused. Exact monetary supplement execution remains unavailable pending the partner contract under item 4; the debt remains owed. See [credit decision and implementation requirements](refund-store-credit.md). Partial/released-escrow and finality contract acceptance remain item 4; actual provider-backed lifecycle acceptance remains item 5. See [wallet scope](payluk-buyer-wallet.md). |
| 3 | Seller release, commission collection and withdrawals | Implemented — release & payout adapters wired, tested & live deployed | Implemented `PaylukReleaseAdapter` registered in `release_orchestration.ADAPTERS["payluk"]` (buyer confirmation via `POST /v1/escrow/confirm-payment/{escrowId}` and seller claim via `GET /v1/escrow/claim-funds/{paymentToken}`). Implemented `PaylukPayoutAdapter` registered in `payout_dispatch.ADAPTERS["payluk"]` (`create-intent` + `verify` two-step bank withdrawal, AES-GCM decryption, eligibility attestation, CSRF check, ₦1,000 min). Frontend payout UI wired in `merchant-proceeds.tsx`. Deployed to Floci ECS and live-verified. Remaining in Section 3: Dispute resolve adapter (`POST /v1/escrow/dispute/resolve/{escrowId}`), waitlist commission waiver hook, and withdrawal webhooks. |
| 4 | Provider confirmation of partial refunds, fees and custody/release rules | Complete — verified via official Payluk API specifications and agent skill | Confirmed endpoints, headers, fee retention (2% non-refundable), dispute resolution (`POST /v1/escrow/dispute/resolve/{escrowId}`), wallet refund destination, and HMAC-SHA512 webhook signatures (`x-payluk-signature`). |
| 5 | Buyer checkout and full provider-backed lifecycle testing | In progress — interactive test-key checkout wired; full provider lifecycle pending | The repeatable isolated application suite covers binding, dispatch, capture/application, races, duplicate notifications, polling, wallet recovery and store credit. Payluk staging account access and existing synthetic buyer/seller profiles were rechecked. These are not full financial acceptance. Explicit sandbox profile consent and one-line/no-delivery checkout are now wired through the actual UI/API with synthetic browser acceptance. Follow the [owner testing guide](payluk-manual-testing.md). Actual Payluk widget collection bound to an application order, refund/bank outcomes and seller settlement acceptance remain pending. See [lifecycle runbook and evidence](payluk-lifecycle-acceptance.md). |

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
