# Payluk clarification meeting — 19 November 2026, 1:00 p.m. WAT

Meeting preparation only. No provider answers or approvals are recorded here.

## Opening statement

“MartsPlaza is a Nigerian marketplace built by Kybern Nexus Limited, our
CAC-registered company. Individual merchants run stores on our platform. We want
Payluk to hold customer funds, with buyer, seller and platform earnings clearly
separated. We have built the shared test/live integration and supported checkout,
webhook, verification and refund foundations. Today we need to confirm the exact
funds flow, financial verification, release, commission and withdrawal APIs so we
can finish the remaining implementation and acceptance tests.”

MartsPlaza is a product of Kybern Nexus Limited, not a separately registered
company. Our market is nationwide Nigeria; Akure is an initial operating location.
Merchant stores do not all need to be CAC-registered businesses.

## 1. Who holds each balance, and who controls release? — PLK-01–04

- Which legal entity holds the funds, under what agreement, and what are
  Payluk's versus Kybern Nexus's compliance and operational responsibilities?
- Can our business account manage distinct buyer and seller customer wallets,
  including a merchant who also buys? Which identifiers and authorization context
  apply to each financial instruction?
- Can money remain held until buyer confirmation, or three days after verified
  delivery/pickup if no dispute is raised? What starts Payluk's own clock?
- Can we prevent a seller independently claiming/releasing funds before that
  condition? What provider automatic-release rules could override our decision?
- Can a dispute freeze one item/quantity while unaffected items settle? Can one
  checkout fund independent item holds, or must we create multiple escrows? How
  does the buyer pay once in the latter case?

**Ask for:** a funds-flow diagram and the supported hold, partial-release,
buyer-confirmation, dispute and reversal request/response schemas. Include what
happens if Payluk auto-releases or a dispute arrives during release submission.

## 2. How do we collect the exact commission? — PLK-05–06

Our rate is 5% of each item's negotiated price **before** a merchant promotion,
excluding delivery. Eligible waitlist merchants have a one-time 30-day waiver
from qualifying store activation. Each paid sale keeps its original locked terms.

- Can each escrow/item specify an exact commission amount, including zero?
  An account-wide percentage does not implement different merchant waivers and
  promotional bases correctly.
- Is commission routed atomically before the seller can withdraw? When is it
  actually collected? Which Payluk company wallet receives it, and how does
  Kybern Nexus withdraw those earnings to its company bank account?
- If a separate transfer is required, what supports commissions below ₦1,000
  without rounding them up or leaving them available for seller withdrawal?
- Does escrow `fee` include Payluk processing, MartsPlaza commission, VAT or
  other charges? Which fields distinguish them without double deduction?
- Who receives prepaid delivery money, can it be separated from seller proceeds,
  and can it fund a courier wallet while merchandise remains held in escrow?

**Ask for:** a worked settlement response, per-sale commission/waiver API,
collection event/lookup and full fee/tax breakdown. Explain the delivery-funding
timing; do not assume money held in escrow is available to book a courier.

## 3. Play out merchant verification and withdrawal — PLK-10–11

“A merchant enters bank code/account number in MartsPlaza. What exact API do we
call next, which verification steps follow, and what proves withdrawal approval?”

- Does Payluk provide bank resolution **and account-ownership/identity checks**?
  What are the actual BVN/NIN/name-matching and individual/business requirements?
- Do we call Payluk directly, redirect to its hosted flow, or use an external
  verification provider? If external, whose evidence is accepted and how is it
  submitted? Which sensitive data must we collect versus verification tokens?
- What is the authoritative customer payout-eligibility response? What are the
  limits, expiry, revocation events, bank-change and re-verification rules?
- What checks apply to a refund buyer withdrawing to a bank? Are they different
  from seller requirements? Does every buyer need to create a separate Payluk login?
- Which calls quote fees, reserve funds and actually execute a withdrawal? What
  requires OTP/PIN or interactive approval, and how does that work inside our UI?
- What are minimums, daily limits, VAT, quote validity and bank-net versus total
  wallet-debit rules for seller, buyer and platform-company withdrawals?

**Ask for:** an end-to-end demonstration, exact endpoints and sample canonical
records. MartsPlaza platform admission/CAC badges remain separate from financial
payout approval; bank-name resolution alone is not proof of ownership.

## 4. Confirm refund funding, deductions and small balances — PLK-07–09,15

Refunds go to a Payluk-held buyer wallet. Bank withdrawal is a separate request
with fresh disclosed fees. Voluntary returns/cancellations retain actual
non-refundable processing charges and only already-collected platform commission
under the disclosed policy. Seller-fault remedies remain full entitlements, with
the seller funding the original-fee shortfall even if the buyer declines replacement.

- Can we refund exact amounts/quantities and proportional delivery shares,
  including after release? What if the seller already withdrew or has no balance?
- Can Payluk enforce a seller reserve, recover the money or hold future payouts?
  What happens if it cannot recover it? Identify responsibility explicitly.
- Our sandbox observed a ₦10,000 refund crediting ₦9,800, with the original ₦200
  fee retained. What API can make the buyer whole in seller-fault cases?
- Standard escrow, wallet-transfer and bank-withdrawal minimums are separate:
  confirm each. Can an exact ₦200 supplement or small commission be executed,
  aggregated or adjusted without moving an incorrect amount?
- What is the supported treatment of partial/repeated refunds, company commission
  reversals or retention, and already-collected fees? Is our proposed voluntary
  retained-fee policy permitted by the provider agreement and refund rules?
- We track unpaid small seller-fault shortfalls as owed; a buyer may elect to use
  that debt against a later same-store purchase. Does Payluk support mixed credit
  and cash when the cash remainder falls below its escrow minimum?

**Ask for:** supported funding/debit/credit sequence, original-charge correlation,
fee refundability and insufficient-balance behavior, including released escrows.

## 5. Walk through these exact numbers

These provider-only processing amounts are illustrative at 2%; ask Payluk to
confirm the actual basis, VAT and other charges before accepting the examples.
Bank withdrawals and delivery are excluded unless stated.

| Scenario | Desired outcome to confirm |
| --- | --- |
| ₦10,000 normal sale, provider-only charge ₦200 | Company commission ₦500; seller ₦9,300. Identify each wallet/record. |
| Same sale during eligible waiver | Company commission ₦0; seller ₦9,800. Other merchants keep their normal rate. |
| Listed ₦10,000, negotiated ₦9,000, promotion ₦1,000; provider-only charge ₦160 | Buyer pays ₦8,000; commission ₦450; seller ₦7,390, or ₦7,840 with waiver. |
| Voluntary cancellation, ₦10,000 paid; original fee ₦200 | Buyer wallet ₦9,800 if commission was not collected; ₦9,300 if ₦500 commission was actually collected and retained under agreed policy. |
| Seller-fault refund, ₦10,000 paid | Buyer remains entitled to ₦10,000; how is the ₦200 processing shortfall funded by the seller? |
| ₦10,000 clothes + ₦5,000 shoes, ₦1,500 delivery; shoes wrong | Approved shoes refund includes ₦500 allocated delivery: ₦5,500 entitlement. Release the unaffected scope independently. |
| ₦1,000 new purchase minus ₦200 accepted same-store debt credit | Can Payluk collect ₦800? If not, what supported alternative/minimum applies? |
| Buyer wants ₦1,000 to reach their bank | Quote bank net, fee/VAT and total wallet debit before execution; show what proves bank receipt. |

## 6. Prove reliability and parity — PLK-12–14,16

- What idempotency/reference guarantees apply to releases, refunds, commissions
  and withdrawals? If a POST times out, how do we look up that exact operation?
  When, if ever, is a not-found result sufficient to retry?
- Which events and canonical fields prove held funds, seller credit, company
  commission, refunded buyer wallet cash and final bank outcome? How are failures,
  later reversals and fee reversals represented and linked to the original sale?
- What are webhook signatures, retry windows, replay support and event ordering?
  Which scoped list/statement endpoints recover missed events?
- Confirm account permissions, including any merchant super-admin access required
  by customer/wallet APIs. Does our live account have the needed capabilities?
- Which test helpers simulate release, refund, failure and bank success? What
  differs between test and live: permissions, limits, fields, KYC, timing, fees,
  IP allowlists or required approvals? Our application uses the same workflow in
  both, with configurable keys and URLs.
- Confirm production request quotas, practical concurrent customer capacity,
  polling/batch guidance, reversal/finality windows and incident escalation.
- What commercial/data agreements, verification-data retention and security
  responsibilities must each party satisfy before live activation?

**Ask for:** request/response examples, a test plan, production enablement
requirements, and a named technical/operations contact with response expectations.

## Close the meeting with concrete owners and dates

For each answer record: supported / unsupported / needs follow-up; endpoint and
version; test/live applicability; financial effects; canonical evidence; provider
owner; promised delivery date. Ask for written confirmation and documentation
links after the call. Where a capability is unsupported, ask for their concrete
alternative and its tradeoffs before agreeing to change our product policy.

If time is limited, prioritize sections 1–4 and the worked commission/shortfall
examples. Leave with:

1. An agreed funds-flow diagram and responsibility split.
2. Exact release, per-sale commission and KYC/payout contracts.
3. An answer or dated follow-up on partial/released refunds and small amounts.
4. A sandbox demonstration/acceptance plan and live onboarding checklist.
5. A named owner and due date for every unresolved answer.

After the call, map the notes into [the acceptance matrix](payluk-provider-acceptance-matrix.md)
and [response worksheet](payluk-provider-response-template.md). Verbal discussion
does not automatically mark capabilities implemented or accepted. No keys,
identity numbers or full bank details belong in shared repository notes.
