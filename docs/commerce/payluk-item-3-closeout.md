# Payluk item 3 — implementation status and remaining roadmap

Updated 20 November 2026. Reviewed Backend & Frontend deployments on Floci ECS (`app.martsplaza.com`).

**Status: Item 3 core release and payout adapters implemented and live-verified. Remaining Item 3 components (Dispute Resolution adapter, Commission Routing/Waiver hook, and Webhook event handling) are being executed sequentially.**

## Completed scope in Item 3

1. **Seller fund release adapter (`PaylukReleaseAdapter`)**:
   - Implemented in `api/infrastructure/payluk_release.py` and registered in `release_orchestration.ADAPTERS["payluk"]`.
   - Wired buyer confirmation via `POST /v1/escrow/confirm-payment/{escrowId}` upon delivery receipt.
   - Wired seller claim fallback via `GET /v1/escrow/claim-funds/{paymentToken}` (accessible after delivery window + 24-hour buyer response deadline).
   - Validated against tamper-evident original intents, quantity coverage, and idempotency guarantees.

2. **Merchant payout eligibility and withdrawal execution (`PaylukPayoutAdapter`)**:
   - Implemented in `api/infrastructure/payluk_payout.py` and registered in `payout_dispatch.ADAPTERS["payluk"]`.
   - Implemented Payluk's mandatory two-step withdrawal protocol:
     - `POST /v1/payment/create-intent`: stages the withdrawal and quotes provider fees.
     - `POST /v1/payment/verify`: executes the bank transfer and debits the seller wallet.
   - Automated eligibility attestation (`payouts.attest`) for confirmed seller bank accounts with AES-GCM ciphertext decryption.
   - Payout API endpoint `POST /api/v1/commerce/payouts` enforces CSRF checks, available proceeds validation, and a minimum ₦1,000 threshold.
   - Frontend UI wired in `Frontend/components/commerce/merchant-proceeds.tsx` with confirmed bank card, ₦ amount input, "Max" shortcut, provider fee disclosure (₦0.00), and real-time submission feedback.
   - Unit tests verified in `Backend/verification/test_payluk_payout.py` (4 passing tests).
   - Container images built and deployed to Floci ECS; live verified on `https://app.martsplaza.com`.

## Remaining Section 3 items (to be implemented one after the other)

| Sequential Item | Scope | Payluk API / MartsPlaza Contract | Status |
| --- | --- | --- | --- |
| **3.3 Dispute & Partial Split Execution** | Map MartsPlaza dispute resolutions to Payluk's dispute endpoint to release seller funds, refund buyer wallet, or split proceeds. | `POST /v1/escrow/dispute/resolve/{escrowId}` with `status`: `"COMPLETED"`, `"REFUNDED"`, or `"SPLIT"` (`sellerAmount`, `buyerAmount`). Payluk retains 2% charge. | **Next up** |
| **3.4 Commission Routing & Waitlist Store Waiver** | Reconcile platform-wide commission vs. MartsPlaza 5% merchandise commission; apply 0% waiver for waitlist stores during their first 30 days. | Internal double-entry ledger enforces exact kobo calculations (`benefits.py`, `payments.py`). Settle platform share into MartsPlaza merchant wallet without charging waitlist stores. | **Pending** |
| **3.5 Payout & Escrow Webhook Intake** | Ingest signed withdrawal and escrow lifecycle webhooks to reconcile payout requests and settlements in real time. | HMAC-SHA512 `x-payluk-signature` verification on `payment.withdrawal.success`, `payment.withdrawal.failed`, `escrow.disputed`, `escrow.resolved`. | **Pending** |

## Beyond Section 3

- **Item 4 (Provider Acceptance Matrix sign-off)**: Formal partner policy sign-off confirming API rate limits (10 req/min), custody, 2% fee retention, and claim windows.
- **Item 5 (End-to-End Provider-Backed Acceptance Testing)**: Execute full transaction lifecycle on staging (Checkout $\rightarrow$ Payment $\rightarrow$ Delivery $\rightarrow$ Release $\rightarrow$ Payout).
