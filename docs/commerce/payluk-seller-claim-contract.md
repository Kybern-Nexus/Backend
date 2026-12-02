# Seller-requested release: current contract gap

Rechecked 2 December 2026 against the current official
[claim endpoint](https://docs.payluk.ng/api-reference/escrow/claim-funds.md)
and [documentation index](https://docs.payluk.ng/llms.txt), alongside installed
Payluk skill v1.0.2. The owner's meeting policy remains accepted; this is a
specific API-mapping discrepancy, not a reopening of custody/capability answers.
The owner does not have additional endpoint instructions at present.

## Difference requiring resolution

The adopted policy is: delivered order → seller requests release → Payluk notifies
the buyer → 24 hours to confirm/dispute → verified release if silent.

The published `GET /v1/escrow/claim-funds/{paymentToken}` instead measures the
creation-time delivery window (`maxDelivery` × `deliveryTimeline`) from `paidAt`,
then permits claim one day after that window. It describes immediate closure as
`CLAIMED`, rejects earlier requests, and does not document a distinct request
acknowledgment, buyer-notified timestamp or notice-based response deadline.
These are different clocks. Neither local handover plus three days nor payment
plus a day can stand in for verified provider notice. An authenticated signature,
CLAIMED status alone, or elapsed local time is not matching seller cash evidence.

## Safeguards implemented now

- Payluk release assessment uses only buyer-confirmed eligible quantity. It no
  longer expands it after the legacy local three-day deadline.
- The adapter independently requires the full original buyer-confirmed quantity
  before sending buyer confirmation, including already prepared/submitted work.
- Recovery remains read-only and verifies exact original escrow/seller credit;
  it does not replay buyer confirmation or call seller claim.
- Payluk order responses omit the obsolete three-day confirmation-review clock;
  handover remains recorded, and buyer receipt confirmation remains available.
- New handovers do not schedule legacy release-review deadlines for paid Payluk
  orders. Previously persisted deadline events are ignored for those orders.
  Buyer reminders remain separate from financial release authority.
- No seller-claim endpoint/button or fabricated 24-hour timer is enabled. Existing
  buyer-confirmed pickup/release/payout remains the launch-core path accepted by
  the owner. This guard is not completion of the seller-requested release feature.

## Focused clarification to send to Payluk (draft, not sent)

Hello Payluk team,

We are mapping the release process confirmed in our meeting: after delivery, the
seller requests release, Payluk notifies the buyer, and the buyer has 24 hours to
confirm receipt or dispute before release.

Your current claim-funds documentation instead measures eligibility from paidAt
plus maxDelivery × deliveryTimeline plus one day and says the call closes escrow
as CLAIMED. Please confirm:

1. Which endpoint starts the seller request and buyer notification? Is it the
   existing claim-funds call, and does the documented delivery-window restriction
   still apply when requesting notification?
2. Which API fields/events prove the request was accepted, the buyer was notified
   and the actual 24-hour deadline? Please provide a sanitized response example.
3. After that deadline, does Payluk release automatically or must MartsPlaza call
   claim-funds again? How can an uncertain first response be safely recovered
   without duplicating a financial action?
4. Which canonical escrow status and matching seller transaction identify the
   final release, including a dispute raised during the response window?

We already have buyer-confirmed release and successful sandbox seller payouts.
This question concerns only the request/notice-based fallback mapping.

Thank you.

## Scope

This draft changes no dashboard or provider account setting and sends no message.
No new secret, flag, migration or test-only implementation is required by the
safeguards. Matching test/live keys and endpoints continue to use the same code.
Remaining launch acceptance remains the basic current refund exercise, eligible
waitlist cash benefit and this exact seller-requested mapping. Advanced refund
recovery is still owner-deferred post-launch.

## Verification

The current receipt/release/fulfilment/refund suite passed **150 checks** on
2 December, including legacy queued deadlines and the full buyer-confirmation
submission guard. See [scoped evidence](../implementation/evidence/payluk-receipt-release-safety-2026-12-02.md).
