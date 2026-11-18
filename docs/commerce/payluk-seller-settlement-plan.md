# Payluk fixed checklist item 3 — seller settlement

Started 18 November 2026, following the owner's explicit instruction to defer
item 2's exact original-fee shortfall and advance after the other available work.
This document records the implementation sequence; no seller release or bank
withdrawal is enabled by it.

Implemented: original-sale/seller/receipt/refund preflight, changed release-intent
coverage detection, canonical review fences and narrow zero-local-commission
seller-credit evidence checks. The operator report is read-only and survives
production session expiration. See [the exact implementation and provider
questions](payluk-seller-settlement-contract.md). Item 3 is currently blocked:
actual release, commission collection and seller bank withdrawals are outstanding.

Existing foundations: item receipt/release coverage, dispute holds, immutable
commission and waiver terms, provider-neutral release intents, proceeds journals,
merchant KYC/bank controls, payout reservations, uncertain-result recovery and
assigned financial review. Reuse those contracts rather than creating a second
seller wallet ledger.

1. Bind the Payluk seller customer and original escrow to the existing release
   intent. Recheck receipt/auto-release coverage, outstanding item disputes,
   refund obligations and exact cumulative quantities before the first call.
2. Establish provider-supported release and commission routing. Freeze the
   existing sale's agreed 5% pre-promotion basis or eligible 30-day waiver; exclude
   delivery and apply the controlling launch commercial/refund policy. A local journal alone
   must never be represented as collected MartsPlaza revenue.
3. Reconcile canonical seller credits and platform commission receipts separately;
   only verified eligible proceeds become available. Preserve original fees and
   the deferred buyer-refund shortfall as seller obligations.
4. Connect seller-requested amounts to existing KYC, confirmed bank, exact fee
   quote, reservation, submit-once, lookup and reversal controls. Keep buyer and
   seller balances and authorities separate even for a merchant who also shops.
5. Exercise release/commission/withdrawal races, refunds/disputes before submission,
   retries, timeouts, conflicting receipts and original-account changes. Actual
   provider lifecycle acceptance remains fixed checklist item 5.

Provider confirmation (item 4) must establish supported commission collection,
sub-minimum commission handling, item-level custody/release and funds routing.
Do not assume a merchant dashboard balance or wallet-transfer intent proves
these capabilities. No new fee policy is inferred from the deferred ₦200 issue.

Merchant profile consent, optional missing-phone capture, bank-name resolution
and separate ownership confirmation are now implemented on the approved merchant
screen. These are setup evidence, not KYC or payout approval. See
[bank setup and configuration](payluk-seller-bank-setup.md). Actual item 3
release, commission collection and seller withdrawals remain outstanding.

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](../product/launch-commercial-policy.md) for the controlling rules.

Seller refund-liability projection and payout request/pre-submission fences are now implemented; see [seller refund obligations](seller-refund-obligations.md). Accepted credit remains owed until canonical payment consumes it. This does not enable release or bank execution.

Canonical merchant commission receipt reconciliation is now implemented as a bounded operator read, with immutable encrypted evidence and financial review of unexpected outcomes. It does not initiate collection or enable release/payouts. See [the exact supported scope](payluk-commission-reconciliation.md). The owner reports sending the clarification email; provider confirmation remains pending.

Verified notifications for bound commissions now flow through durable update jobs and a bounded catch-up sweep. Pending or conflicting updates fence payout and voluntary refund decisions before background application. This verified-update path is now supplemented by the bound-receipt polling described below; financial write adapters remain disabled. See [commission update handling](payluk-commission-updates.md).

Durable missing-webhook polling for already-bound commission receipts is now implemented with shared request budgeting, deadline-based financial fences, encrypted latest-response proof and bounded recovery. It does not initiate collection or enable release/withdrawal adapters. See [commission polling](payluk-commission-polling.md).

## Current cycle closeout

Available local implementation is rounded off. Item 3 is blocked on the Payluk contract response, not complete. The [closeout](payluk-item-3-closeout.md) records completed scope and the exact remaining release/routing/payout implementation and acceptance. Do not expand this work cycle with more preparatory slices while those contract gaps remain unchanged.
