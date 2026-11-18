# Payluk refund contract and retained discovery evidence

Updated 18 November 2026. The owner replaced mandatory direct-to-bank refunds
with provider-held buyer wallet refunds and independent, buyer-paid withdrawals.
The current implementation is documented in [buyer wallet](payluk-buyer-wallet.md).
This file retains discovery findings, not an active direct bank-refund adapter.

Actual staging evidence from 17 November:

- A synthetic ₦10,000 seller-paid escrow resolved REFUNDED. Canonical history
  recorded a token-correlated ₦9,800 buyer credit and ₦200 retained original fee.
- Exact seller supplements of ₦200 and ₦900 were rejected by the ₦1,000 transfer
  minimum. A ₦1,000 intent was accepted but was not executed.
- Bank intents quoted ₦10.75 for ₦1,000, ₦107.50 for ₦10,000 and ₦53.75 for
  ₦100,000. Fees are on top of the amount the bank receives.
- No actual bank withdrawal was executed. Test intents and synthetic application
  tests are not evidence of bank receipt.

The 18 November amendment resolves this for newly disclosed voluntary refunds:
retain the actual original processing fee with exact buyer confirmation; retain
commission only when already collected. Protected seller-fault and legacy refunds
still require their full entitlement and verified funding for any original-fee
shortfall. Never over-transfer or silently subsidize it. See
[current refund policy](refund-fee-policy.md).

Implemented staging contracts cover approved full held-escrow refunds, canonical
credit accounting, independent bank withdrawals, dynamic fee consent, reservations,
submit fences and read-only recovery. Partial/released escrow contracts,
OTP/approval/finality semantics and production custody remain provider-confirmation
work under fixed item 4. SPLIT closes escrow and releases the remainder; it cannot
substitute for retaining unaffected items. The complete provider-backed
application lifecycle remains fixed item 5.

POST /v1/payment/verify executes a withdrawal/transfer. Only GET history is used
for uncertain-outcome lookup. The OpenAPI minimum of ₦100 conflicts with the
observed enforced ₦1,000; implementation uses the observed bank minimum.

Sanitized retained evidence:

- docs/implementation/evidence/payluk-bank-refund-contract-2026-11-17.json
- docs/implementation/evidence/payluk-bank-refund-blocker-2026-11-17.json
- docs/implementation/evidence/payluk-withdrawal-fee-quotes-2026-11-17.json

Public sources reviewed: Payluk resolve-dispute, dispute-resolution,
fees-and-settlement, create-payment-intent, verify-payment, payment-history and
verify-account-number documentation. Source hashes are in the contract evidence.
[Provider questions](payluk-bank-refund-provider-questions.md) remain a draft;
no message has been sent.
