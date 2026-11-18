# C-02 refund-policy amendment — 18 November 2026

Backend base `531e0ad`; Frontend base `3c84dfd`, plus this amendment.
Owner approved 5% new-sale commission and voluntary-refund retained fees; a
separate explicit reply preserved seller-fault and undelivered-goods protection.
No provider-backed money movement is claimed by this implementation evidence.

Implemented: exact 5% pre-promotion commission, historic locked 3% compatibility,
unchanged 30-day waiver, frozen checkout fee/return disclosures, cumulative
voluntary deductions using actual original provider allocations and verified
collected commission, buyer-owned CSRF/version confirmation, immutable full
confirmed breakdowns, and wallet preparation/worker enforcement. No public API
can mark commission collected. No unsupported released/partial refund is enabled.

The approved UI's existing refund and checkout policy cards show fee components,
effective percentage and wallet net; merchant settings/benefits show the new rate
and fault exception. `/refund-policy` publishes readable terms. The commercial
policy, specification, provider briefs, completion checklist and privacy-record
requirements were updated together.

Combined isolated PostgreSQL/Redis regression: **202 passed**. Included allocation,
checkout financial estimates, payment/stock, waiver benefits, refund contracts,
purchase return policy, wallet workflow, revised deals, deadline cancellation,
merchant bank setup, seller preflight/settlement, buyer bank-fee consent and
returns. The final focused cookie/CSRF, wallet and deadline run passed **30 checks**, including the final migration schema with immutable full consent snapshots and collection lookup index.
Fresh-head migration and empty downgrade to c03h/re-upgrade passed. Tests use
synthetic provider adapters and prohibit actual provider sockets. Frontend production build, TypeScript and focused lint passed; these are separate from real-browser/provider acceptance.

The original-fee shortfall is now resolved by policy for newly disclosed voluntary
refunds. Protected or legacy full-entitlement refunds still require verified
funding when the partner retains a fee. Items 3–5 remain unfinished: actual seller
release/commission/withdrawals, provider contracts and complete real lifecycle.
