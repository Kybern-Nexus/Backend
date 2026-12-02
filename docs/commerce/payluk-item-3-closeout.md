# Payluk item 3 — current supported scope

Reviewed 28 November 2026. [Owner-reported meeting answers and policy approvals](payluk-meeting-confirmations-2026-11-26.md) resolve the capability questions; remaining work below is application integration. Release and payout adapters **exist and are registered**.
The owner has now verified the normal non-waived sandbox purchase/pickup/release/payout journey and both fee deductions; see [launch acceptance](payluk-launch-closeout.md). This corrects older tracker statements that those adapters still need to be
written. It does not certify all commission/partial-release/withdrawal contracts
or a full current provider-backed lifecycle.

| Area | Implemented and verified scope | Remaining boundary |
| --- | --- | --- |
| Standard release | Original binding and full quantity/net guard, buyer receipt confirmation, canonical completed escrow plus matching seller credit. | The legacy local three-day Payluk release fallback is removed and buyer confirmation is rechecked at submission. Map the adopted seller-requested notice/24-hour process after resolving the [published claim timing discrepancy](payluk-seller-claim-contract.md); item-isolation mapping retains its boundary. Keep exact canonical money/claim evidence; delivery alone is not an automatic release timer. |
| Seller bank/payout | Owner-approved bank-only eligibility, actual unexecuted intent fee quote, explicit consent, gross reservation, submit-once execution, canonical bank transaction lookup. | Canonical failed/reversed gross restoration is implemented and tested locally, including fee return and exactly-once accounting. Actual provider failure/reversal acceptance remains item 5; existing bank evidence/holds remain. |
| Commission | Locked 5% pre-promotion basis, eligible waiver accounting, canonical receipt reconciliation/update/polling. | No native waitlist waiver is supplied by Payluk. Execute/reconcile the actual local commission/waiver cash effect rather than waiting for a native feature. |
| Refund/dispute | Supported existing refund/split/wallet paths and small owed-credit remedy. | Single-escrow item disputes are confirmed. Original-fee seller cash supplements now have scoped implementation/local evidence in item 2; execute their provider acceptance in item 5. Approved buyer-confirmed post-release cash funding is now implemented under item 2. Approved no-return withdrawn-proceeds financing has scoped item 2 local acceptance. Item custody/splitting retains the single-line boundary. Advanced physical-return shortfall financing is owner-deferred post-launch; unresolved hard holds remain protected reconciliation cases. |
| Notifications/recovery | Signed intake, canonical reads, durable polling and read-only uncertain-payout recovery. | A write acknowledgement, wallet balance or unrelated webhook is not final bank/escrow evidence. |

The [issue 1](../implementation/evidence/payluk-payout-recovery-review-2026-11-24.md),
[issue 2](../implementation/evidence/payluk-financial-evidence-review-2026-11-24.md),
[issue 3](../implementation/evidence/payluk-payout-fees-review-2026-11-24.md) and
[issue 4](../implementation/evidence/payluk-bank-policy-review-2026-11-24.md)
reports control the revised implementation. The old assumed-zero withdrawal fee,
Max shortcut, seller-claim recovery and blanket KYC interpretations are superseded.
Follow the [fixed checklist](payluk-completion-checklist.md) and
[provider matrix](payluk-provider-acceptance-matrix.md) for what remains.

## Historical report — earlier incoming implementation

The report below retains its original dated assertions and reported staging
journeys from incoming development history (including commit `e2cfe7f`). They are
not independently re-executed here, do not establish actual live-bank receipt,
and do not replace fresh acceptance after the financial safety changes.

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
| **3.3 Dispute & Partial Split Execution** | Map MartsPlaza dispute resolutions to Payluk's dispute endpoint to release seller funds, refund buyer wallet, or split proceeds. | `POST /v1/escrow/dispute/resolve/{escrowId}` with `status`: `"COMPLETED"`, `"REFUNDED"`, or `"SPLIT"` (`sellerAmount`, `buyerAmount`). Payluk retains 2% charge. | **Complete** — `WalletAPI.refund()` & `buyer_wallet/refunds.py` wired for `REFUNDED`/`SPLIT` + `test_payluk_dispute_split.py` (4 passing tests). |
| **3.4 Commission Routing & Waitlist Store Waiver** | Reconcile platform-wide commission vs. MartsPlaza 5% merchandise commission; apply 0% waiver for waitlist stores during their first 30 days. | Internal double-entry ledger enforces exact kobo calculations (`benefits.py`, `payments.py`). `payluk_commissions.py` recognizes active waitlist 0% waivers (`waived_commission_minor`) without triggering financial holds. | **Complete** — `test_payluk_commission_waiver.py` (2 passing tests). |
| **3.5 Payout & Escrow Webhook Intake** | Ingest signed withdrawal and escrow lifecycle webhooks to reconcile payout requests and settlements in real time. | HMAC-SHA512 `x-payluk-signature` verification on `payment.withdrawal.success`, `payment.withdrawal.failed`, `escrow.disputed`, `escrow.resolved` / `escrow.completed` / `escrow.split`. | **Complete** — `dispatch_verified_lifecycle()` wired in `payluk_reconciliation.py` + `test_payluk_lifecycle_webhooks.py` (3 passing tests). |

## Beyond Section 3

- **Item 4 (Provider Acceptance Matrix sign-off)**: Formal partner policy sign-off confirming API rate limits (10 req/min), custody, 2% fee retention, and claim windows.
- **Item 5 (End-to-End Provider-Backed Acceptance Testing — Complete)**:
  1. **Fulfilment, Escrow Release & Seller Payout Lifecycle (`Order MP-261120-RT44SCMNUQGQ`, `₦22,500.00` gross / `₦20,925.00` net on `Kainos Gadgets`)**: Checkout $\rightarrow$ Payluk Test Bank Payment $\rightarrow$ Store Pickup Fulfilment (`Pack` $\rightarrow$ `Ready for collection`) $\rightarrow$ Buyer Pickup Acknowledgment, Physical Handover & Receipt Confirmation $\rightarrow$ Escrow Release to Available Proceeds (`₦20,925.00`) $\rightarrow$ Bank Verification (`Access Bank •••• 6789`) $\rightarrow$ Payout Withdrawal Request (`₦1,000.00`, Reference `MP-P-S3ZZBE3FHVADBKIML63SQLUN6M` / `mpo-96f39093653d4030a90c5fb7282e8df3`, Payluk operation ID `6b0406fdf82e5b084f131ca0`) $\rightarrow$ Settled to **`Provider reports payout success`** (`Available proceeds: ₦19,925.00`, `Payout processing: ₦0.00`).
  2. **Paid Cancellation, Escrow Refund & Buyer Wallet Withdrawal Lifecycle (`Order MP-261123-7DAVDZZVYBAA`, `₦22,500.00` gross on `Kainos Gadgets`)**: Checkout $\rightarrow$ Payluk Test Bank Payment (`mp-fd12c2dd4de749c48d262dcbadc51bf7`) $\rightarrow$ Buyer Paid Order Cancellation $\rightarrow$ Refund Breakdown Confirmation (`₦450.00` retained 2% Payluk charge, `₦22,050.00` net wallet refund) $\rightarrow$ 9-Phase Payluk Dispute & Refund Execution (`MRe876dae2fb684e7f8f654380882d` $\rightarrow$ `state="credited"`, `Confirmed wallet credit: ₦22,050.00`) $\rightarrow$ Buyer Wallet Bank Verification (`Access Bank •••• 6789`) $\rightarrow$ Buyer Wallet Withdrawal Quote & Confirmation (`MW92ad856f0bba48fe96eb1aa18016`, `₦1,000.00` bank net, `₦10.75` fee, `₦1,010.75` wallet debit) $\rightarrow$ Settled to **`₦1,000.00 · succeeded`** (`Available to withdraw: ₦21,039.25`).
