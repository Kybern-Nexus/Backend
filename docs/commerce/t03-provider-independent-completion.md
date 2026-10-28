# T-03 provider-independent completion boundary

The local flow implements accounting records and trusted provider-neutral
contracts. It does not custody money or activate live withdrawals.

| Area | Local behavior | Remaining acceptance owner |
| --- | --- | --- |
| Receipt | Exact item/quantity acknowledgments, whole physical-unit protection, immutable history, partial measured quantities in buyer UI | T-04 supplies current dispute/refund coverage |
| Release | Verified handover starts the original 72-hour window; explicit satisfactory receipt immediately triggers review; durable intents, one submission fence, lookup recovery, immutable counter-evidence and quantity-level booking | Accepted custody adapter and T-04 complete coverage |
| Reminders | Original-clock 24/48-hour deadlines create immutable remaining-item intents; completed/blocked/expired orders are suppressed | E-05 notification delivery and delivery receipts; T-04 revalidation |
| Eligibility | Expiring/revocable trusted KYC and beneficiary bindings, strict provider fee/net quotes | Signed provider KYC/bank/quote integration |
| Withdrawal | Atomic available-to-processing reservations, minimal candidate locking, exact allocations, timeout lookup, failure/return/reversal accounting | Accepted provider SDK and signed sandbox evidence |
| Merchant UI | Real pending/available/disputed/processing balances, owned paginated payout history, quoted fees/net and confirmed returned amounts; unavailable/error states; disabled withdrawals | Live request/review form requires an actual verified beneficiary and accepted quote |
| Reconciliation | Frozen raw facts, wrong-target protection, non-financial authorized case review, immutable local observation-window matching | E-04 staff authority and partner-authorized economic correction/settlement |
| Observability | Privacy-safe workflow spans/counters; financial backlog collection and operational alerts documented separately | Production alert routing and accountable incident ownership |

## Allocation resource bound

`PAYOUT_MAX_ALLOCATION_ITEMS` defaults to 1000, configurable from 1 to 10000.
Candidate materialization is bounded and a small request locks only the prefix
needed. Every balance and paid-order condition is rechecked under the existing
store/order/item locks. If an unusually fragmented amount needs more entries,
the whole request rejects without earmarking any proceeds. It does not silently
reduce the requested amount or create a fee. Merchants can request a smaller
amount; operators can review resource capacity before increasing the bound.
This operational limit must be considered during provider launch/load acceptance.

## Reminder contract for E-05

The dispatcher schedules `commerce.receipt.remind_first` and
`commerce.receipt.remind_final`; the ordinary database-only worker handler records
`commerce_receipt_reminders`. Broker payloads contain only order/handover IDs.
`awaiting_notifications` means an immutable intent exists, **not that a push,
email or WhatsApp message was sent**. E-05 must supply a separately idempotent
notification/delivery record, scoped to the buyer and reminder identity.

Before sending, E-05 must re-read current ownership, handover, receipt quantities,
T-04 disputes/refunds/cancellation and the original confirmation deadline. A stale
intent must not prompt confirmation of disputed/returned goods. Do not send after
the original window or restart it. Links should open the owned order review,
never acknowledge receipt, decide a dispute or authorize a financial release.

Live provider setup, acceptance of bank/custody statements, commission settlement
and financial correction are explicit dependencies. A passing local report or a
staff acknowledgment cannot substitute for these authorities.
