> 26 November update: [the owner confirmation record](payluk-meeting-confirmations-2026-11-26.md) supersedes the earlier pending-provider questions below. Custody, item disputes, wallet transfer amounts, payout fee reversals and the adopted request/notice release policy are confirmed. Waiver and post-release refund funding belong to MartsPlaza; remaining integration is not a blanket request for another provider reply.

# Payluk seller settlement preflight and remaining contracts

> Current review, 25 November 2026: this document describes the read-only
> settlement preflight and its historical contract questions. Release/payout
> adapters now exist; see the [current item 3 scope](payluk-item-3-closeout.md).
> Their existence does not resolve exact commission/waiver routing, partial
> release/funding or every custody/fee contract. The owner-approved bank-only
> policy supersedes the old additional-KYC question below.

## Historical scope notes

Launch verification clarification (24 November 2026): the owner reported Payluk
requires bank-account resolution only and does not provide or require further
merchant-customer KYC. The approved [launch verification policy](../product/merchant-verification-launch-policy.md)
replaces the earlier unanswered verification question below; other financial
contract questions remain separate. Bank confirmation is not identity approval.

# Payluk seller settlement: implementation and contract gap

18 November 2026. Fixed checklist **item 3 is blocked pending Payluk confirmation**. Available local work is rounded off; see [the closeout](payluk-item-3-closeout.md). No financial
adapter is registered and no seller release, commission collection or bank
withdrawal is enabled by this work.

## Implemented

`api/infrastructure/payluk_seller_settlement.py` builds an immutable, read-only
preflight from the original sealed Payluk order/attempt, frozen ledger terms,
current seller identity, receipt/quantity coverage and any active release intent.
It checks existing payment recovery, original-fee/refund obligations, known
canonical settlement review and changed intent coverage. Commission is read from
the paid sale; it is never recomputed from today's merchant settings.

The report separates local eligibility from partner acceptance. A full verified
receipt does not prove that MartsPlaza has collected commission. A provider
wallet balance does not prove that one order settled or that a bank received
money. Delivery remains separate from seller proceeds and platform revenue.

A strict evidence validator handles the narrow full-escrow case where the frozen
local terms owe no MartsPlaza commission and contain no delivery charge. It
requires original escrow identity/terms, completed—not seller-claimed—status,
exact successful seller credit, original token/customer/currency and exact net
and fee. Stale or locally blocked contexts are rejected. Its result is evidence,
not `TrustedRelease`, a bank receipt or acceptance of the provider fee split.
Nonzero commission and delivery require separate validated routing contracts.

The builder owns its transaction, preserves buyer/order/attempt lock ordering and
returns plain immutable values that survive production session expiration. It
creates no ledger journals, release intents or provider requests.

Internal operator usage, with the existing staging/reconciliation configuration:

```sh
.venv/bin/python scripts/report_payluk_seller_settlement.py --order-reference MP-EXAMPLE
```

Use an actual public order reference. The output contains no internal customer,
item or escrow identifiers, bank details or credentials. This is an operator
report, not a public endpoint or a substitute for merchant authorization.

## Why automatic commission routing is still blocked

The current public fees documentation describes an account-wide merchant
commission configured in the Payluk dashboard. The published standard escrow
creation schema does not expose a per-escrow commission amount or waiver.
That is a documentation gap requiring partner confirmation, not proof that a
private capability cannot exist.

MartsPlaza's agreed policy needs both per-merchant 30-day waivers and commission
on the negotiated price before merchant promotions. Setting the merchant account
rate globally to 5% cannot implement that faithfully.

Worked acceptance case, assuming Payluk quotes a ₦160 provider-only fee:

| Component | Regular merchant | Eligible waitlist merchant |
| --- | ---: | ---: |
| Agreed price before promotion | ₦9,000 | ₦9,000 |
| Merchant promotion | ₦1,000 | ₦1,000 |
| Merchandise paid by buyer | ₦8,000 | ₦8,000 |
| MartsPlaza commission | ₦450 | ₦0 |
| Quoted provider-only charge | ₦160 | ₦160 |
| Seller entitlement before bank withdrawal costs | ₦7,390 | ₦7,840 |

Any delivery charge is a separate liability/routing decision. The quoted fee in
this example is illustrative; implementation must read actual provider amounts.
The escrow `fee` can include merchant commission, so it must not be treated as a
provider-only charge while also deducting MartsPlaza commission a second time.

A read-only check of an existing, separately funded synthetic sandbox escrow
showed a successful seller credit of ₦196,000 with a recorded ₦4,000 fee. That
confirms the inspected seller credit's net/fee representation, not MartsPlaza
commission collection, waiver compliance or the application's release flow.
Sanitized observations and public source hashes are in the evidence JSON.

## Exact questions for Payluk (clarification email reported sent by owner)

1. What supported API represents the fixed ₦450 commission and per-escrow ₦0
   waiver in the worked case? Please provide the request and canonical settlement
   records, or the supported alternative to an account-wide percentage.
2. How do canonical records distinguish provider-only fees, MartsPlaza commission,
   seller net and delivery? Which reference/token/customer fields correlate each
   movement, including commission reversals on refunded quantities?
3. If collection uses a separate transfer, what route credits MartsPlaza's own
   merchant wallet, how are sub-minimum amounts handled, and what prevents seller
   withdrawals or direct claims from consuming uncollected commission?
4. Can customer claims/release be restricted to MartsPlaza's verified receipt or
   verified-receipt-plus-three-day window? The documented one-day-after-delivery-
   window claim is not our automatic-release rule.
5. What identity and bank-ownership checks does Payluk require for merchant-customer payouts? Does it provide the APIs/hosted flow, or accept MartsPlaza verification from an external provider? What evidence, eligibility, expiry and revocation contracts apply? MartsPlaza platform/CAC approval is distinct from financial payout eligibility.

Voluntary refunds now follow the owner-approved retained-fee policy; exact protected-refund monetary supplements remain partner-dependent; the optional small-shortfall store-credit remedy is implemented. No additional fee,
waiver, custody, batching or refund policy is inferred here. These questions belong
to existing checklist item 4; the complete provider-backed lifecycle is item 5.

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](../product/launch-commercial-policy.md) for the controlling rules.
