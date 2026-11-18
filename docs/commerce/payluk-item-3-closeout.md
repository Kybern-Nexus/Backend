# Payluk item 3 — local work closeout and partner handoff

18 November 2026. Reviewed Backend `ce1eb81`, Frontend `06cfb44`.

**Overall status: blocked by the supported Payluk contract. Item 3 is not fully
implemented or accepted. Available provider-independent work is rounded off.**
The owner has sent the clarification email; no provider response has yet been
accepted. This closes the current work cycle, not the original item or its
financial acceptance criteria. Remaining implementation is still item 3; it has
not been moved into the item 4 confirmation or item 5 acceptance buckets.

## Completed local scope

- Original sealed-sale/seller/receipt/dispute/refund release preflight and narrow
  seller-credit evidence validation.
- Provider-neutral release intents, quantity coverage and durable execution /
  recovery contracts; actual Payluk release is not wired.
- Merchant payment-profile consent, encrypted bank-name resolution and explicit
  ownership acknowledgement; these do not establish identity or bank ownership.
- Proceeds and refund liabilities, canonical commission receipt reconciliation,
  immutable encrypted evidence, verified-update jobs/catch-up and missing-webhook
  polling for already-bound commission receipts.
- Shared API budgeting, financial freshness/review fences, duplicate handling,
  retries and failure evidence.
- Provider-neutral payout eligibility/quote/reservation/submission/lookup and
  reversal contracts, with merchant proceeds/history UI and honest unavailable
  states; actual Payluk seller withdrawals are not wired.

Latest combined evidence at `ce1eb81`: **355 passed, 1 optional browser case
skipped**, migration and Compose validation passed. This closeout changes
tracking/documentation only; that validation is prior implementation evidence,
not a new full test run or actual provider acceptance.

## Exact remaining implementation and acceptance

| Remaining item 3 work | Payluk answer needed | Work and acceptance after that answer |
| --- | --- | --- |
| Seller fund release | Supported buyer-confirm/release authority, item/quantity holds and partial release; prevention of early independent claims; verified receipt / three-day timing | Implement and register the Payluk release adapter against original durable intents. Validate exact seller credits, disputes/refunds before submission, changed coverage, duplicate execution, uncertain results and late adverse outcomes. No local receipt or staff decision may manufacture financial approval. |
| Commission routing/collection initiation | Exact per-sale commission/waiver and fee composition; supported company-wallet route and sub-minimum handling; delivery separation | Implement the actual supported routing request and canonical split mapping. Prove the locked 5% pre-promotion basis, 30-day waitlist waiver and original sale terms. Existing receipt reconciliation records what arrived; it does not initiate the missing movement. |
| Merchant payout eligibility and execution | Which identity/ownership evidence Payluk requires or accepts from MartsPlaza; authoritative customer eligibility and revocation fields; bank/beneficiary and fee/limit contracts | Implement accepted verification-provider or Payluk onboarding, trusted eligibility and exact payout quotes, bind the original confirmed beneficiary, connect the merchant payout API and adapter, and prove submit-once/lookup/reversal recovery. Name resolution and a merchant acknowledgement cannot enable withdrawals. |

A concrete commission acceptance example is already recorded in
[the contract gap](payluk-seller-settlement-contract.md): agreed price ₦9,000,
merchant promotion ₦1,000, buyer merchandise payment ₦8,000, commission ₦450 or
₦0 under an eligible waiver. With an illustrative provider-only fee of ₦160,
seller entitlement is ₦7,390 or ₦7,840 respectively. Delivery is separate and
actual partner fees must be verified. No global percentage or transfer minimum
is silently substituted for this rule.

MartsPlaza owns platform merchant admission and optional registered-business/CAC
verification. Whether Payluk provides financial verification, accepts an external
provider's MartsPlaza checks, or requires a hosted flow is still unconfirmed.
Individual merchants are not automatically required to be CAC-registered.

## Current gates and next step

Source review confirms the release and payout adapter registries remain empty.
The public merchant payout POST returns 503 without initiating a payment.
Staging flags cannot create accepted KYC or bypass those missing adapters.
No live Payluk request or funds movement was made for this closeout.

Resume item 3 when the response supplies the supported request/response schemas
and financial responsibilities. Map those answers to the three rows above,
implement the corresponding adapters, then run their acceptance scenarios.
Item 4 records partner agreement to the financial rules; item 5 proves the actual
complete provider-backed order lifecycle and bank outcomes. Neither is inferred
from the local tests or this document.

The item 4 [acceptance matrix](payluk-provider-acceptance-matrix.md) and [response worksheet](payluk-provider-response-template.md) now provide the structured handoff for reviewing the pending reply. Preparing them does not close any provider gap or change the implementation status above.
