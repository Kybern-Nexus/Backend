# Seller withdrawal fees and explicit consent

Review issue 3, implemented 2026-11-24. Sales commission, the original escrow
processing fee and the bank withdrawal fee are separate charges. This flow
never computes a withdrawal fee from a hardcoded tariff or treats an absent
provider fee as zero.

## Merchant flow

1. Enter the amount that should reach the bank (at least ₦1,000).
2. Choose **Review fees**. MartsPlaza stages an unexecuted Payluk withdrawal
   intent and reads its actual fee, including whatever charges the provider
   includes in that returned amount.
3. Review the bank amount, provider fee, total proceeds deduction and expiry.
   Acknowledge that exact fee/total, then choose **Confirm withdrawal**.
4. Confirmation atomically reserves the total from eligible available proceeds.
   The worker checks the same intent's details/fee again, executes that intent
   once, then verifies the canonical bank transaction before completing it.

Example: ₦1,000 bank amount + a quoted ₦10.75 fee requires ₦1,010.75 of
available proceeds. Before confirmation, no withdrawal is executed and no
proceeds are reserved. Quote creation itself does not authorize a bank payment.

If the total exceeds available proceeds, confirmation is unavailable and the
server also rejects it. **Adjust amount for this fee** subtracts that observed
fee from the available balance. The merchant must request a fresh quote for the
adjusted amount, since a different amount can produce a different fee. The old
**Max** shortcut and static **Provider fee: ₦0.00** display are removed. This
adjustment is not a guarantee of the mathematical maximum under every provider
fee schedule.

Quotes expire at the earlier of ten minutes or the bank confirmation's expiry.
Changing the bank or credential scope requires a fresh quote. Unknown/missing
fee evidence remains unavailable; it does not produce a free withdrawal.

## API and durability

- `POST /api/v1/commerce/payouts/quotes`: strict client nonce and bank amount in
  integer kobo. Cookie ownership, CSRF, per-user/IP rate limits and the shared
  provider account budget apply. The response includes fee, total, expiry and
  opaque quote/version values for transport; internal IDs are not UI labels.
- `GET /api/v1/commerce/payouts/quotes/{quote_id}`: owned status; uncertain quote
  creation recovers through transaction reads only. A lost response never
  authorizes another intent creation for the same command.
- `POST /api/v1/commerce/payouts`: strict client nonce, quote ID, quote version
  and `acknowledged: true`. The server constructs the gross payout amount from
  stored provider evidence, not browser-submitted amounts or fees.

A durable creation fence is committed before provider I/O. Quote evidence is
stored encrypted. Database guards prevent changes to the bound amount, bank,
identity, expiry and accepted fee evidence. Consent, consumption, existing
ledger reservation and execution outbox creation share one transaction.
Repeated confirmation returns the original payout without reserving twice.
The provider reference used when quoting is reused through execution.

The worker does not create a second intent. Expired/missing quotes and changed
provider fees cannot execute. Unknown results preserve the existing financial
submission fence and reserved proceeds for bounded reconciliation. Previously
queued zero-fee requests without this consent record require reconciliation;
they are not silently submitted under a guessed fee.

## Local testing

After obtaining these code changes, apply the backend migration (only the
isolated verification database was migrated during implementation):

```sh
docker compose --env-file .env.compose -f compose.dev.yaml exec -T api venv/bin/alembic upgrade head
```

Run API, worker and dispatcher from the same updated version and configured
provider environment. The same implementation supports test/live endpoints and
keys; no separate production integration is required.

On **Your payouts**, with eligible released proceeds and a confirmed bank:

- Request a smaller amount, review the actual fee and total, and confirm only
  after acknowledging them. Watch the existing payout history for completion.
- Request the full available balance. If a fee applies, verify confirmation is
  blocked. Adjust the bank amount and review its new quote before confirming.
- Let a quote expire, or change bank accounts before confirming. A fresh quote
  must be required.
- Retry a lost quote/confirmation response. It must recover/replay the existing
  command, not create or execute another payout.

Use test keys for self-testing. Implementation checks used synthetic provider
responses and real isolated PostgreSQL; no live payout was initiated. Financial
verification follows the owner-approved [bank-only launch policy](../product/merchant-verification-launch-policy.md).
Bank confirmation does not certify identity or business verification.

Source: https://docs.payluk.ng/api-reference/payments/create-payment-intent
and https://docs.payluk.ng/api-reference/payments/verify-payment. The documented
intent response includes amount, fee, bank details, reference and pending status;
verify is the separate money-moving step.

## Confirmed payout returns — 26 November 2026

The owner confirmed that failed payouts return both the bank amount and the
withdrawal fee/VAT. The current [webhook contract](https://docs.payluk.ng/concepts/webhooks)
also describes terminal withdrawal failure as making the customer wallet whole.
A fully matched customer-scoped canonical failed/reversed withdrawal now restores
the original gross reservation once; the execution acknowledgement is still not
a receipt. Existing operation/reference, bank, currency, amount, fee, provider
scope and timestamp validation remains enforced. Buyer wallet withdrawal returns
use the same accepted contract and preserve original success history.

For a ₦1,000 payout with ₦10.75 quoted fee, ₦1,010.75 returns to availability.
This concerns withdrawal charges, not the non-refundable original purchase fee.
See [implementation evidence](../implementation/evidence/payluk-withdrawal-returns-2026-11-26.md).
