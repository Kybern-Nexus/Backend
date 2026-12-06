# Payluk seller-notification release contract — 6 December 2026

Status: current official documentation rechecked; implementation remains blocked
only for the notification-first seller-initiated silence fallback, not ordinary
buyer-confirmed release or payouts already supported.

The official [claim route](https://docs.payluk.ng/api-reference/escrow/claim-funds.md)
and [API index](https://docs.payluk.ng/llms.txt) still describe GET
/v1/escrow/claim-funds/{paymentToken} as closing escrow as CLAIMED after the paid
escrow's configured delivery window plus one day. No documented notification-first
request/notice timestamp/24-hour response result was found in the current index.
That is not the owner-confirmed policy of a delivered order, seller request,
provider buyer notification and a response period beginning at that notification.
A GET here is a financial write; it was not called as a contract-discovery probe.

The existing adapter remains unexposed as a notice request. Delivery records and
notification delivery never start a local silence countdown or authorize release.
Explicit buyer receipt/dispute and provider-confirmed funds effects retain their
existing guarded paths. No duplicate seller-request UI or fabricated provider
response fields were added while this financial contract is unresolved.

Prepared follow-up for Payluk (not sent):

We have implemented delivery review and explicit buyer confirmation. In our
meeting you confirmed a seller request causes Payluk to notify the buyer and
allow 24 hours to confirm receipt or dispute before release. Your published
claim-funds GET currently closes the escrow after a period counted from payment.
Please provide the endpoint/method and request/response or webhook schema for:

1. Starting the buyer-notification process without immediately releasing money.
2. Confirming notification was sent and the authoritative start/deadline time;
   explain failure, retries and the meaning of an accepted request.
3. Reading request status after an ambiguous timeout, with a stable idempotency
   key or equivalent duplicate-prevention contract.
4. Holding disputed item/milestone funds while only eligible items are released,
   and stopping a pending claim when a buyer raises a dispute.
5. Matching the final release to canonical escrow/wallet transaction evidence.

If the documented claim endpoint now implements that process, please confirm the
changed semantics and give an exact sandbox example. We will test it with sandbox
keys before enabling the fallback. Switching production keys/endpoints should
then use the same application flow; no test-only bypass will be introduced.
