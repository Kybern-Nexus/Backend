# Courier delivery, buyer receipt and seller release

## Owner-approved delivery review policy — 6 December 2026

This amendment supersedes earlier guidance that blocked all delivery receipt
confirmation pending rider OTP, or treated courier delivery as verified handover.

- Only canonical provider reads matching the paid booking, destination, courier,
  charge and all current parcels can record `carrier_delivered`. An unsigned
  webhook alone never establishes delivery. Partial parcel completion stays visible
  in tracking; the whole-order review notification waits for all required parcels.
- Record the exact paid item quantities and observed time in an immutable,
  sequenced lifecycle event. Label this **Courier marked delivered**, not verified
  handover or buyer-confirmed receipt. Repeated reads create one event/outbox intent.
- Notify the buyer through the existing in-app, configured email and push pipeline:
  confirm received items or raise a dispute. Notifications do not confirm receipt.
- The buyer explicitly confirms selected received quantities through the existing
  receipt endpoint. Payment reconciliation, current item scope, dispute/cancellation
  holds and idempotency still apply. Canonical courier delivery also permits purchase
  reviews without requiring satisfactory
  receipt confirmation or dispute closure. Negative feedback never requires payment
  release. Store pickup keeps its verified-code review eligibility.
- Missing, incorrect or damaged goods can be disputed without confirming receipt.
  A disputed quantity remains held; confirmation of other quantities does not clear it.
- Courier delivery starts **no local silence-release countdown**. If the buyer does
  not respond, the seller initiates Payluk's release-request process. The agreed
  24-hour response period starts only after provider-confirmed buyer notification,
  not at carrier delivery or a local seller click. Only confirmed provider release
  can move proceeds to available. The old three-day automatic Payluk release policy
  is superseded; historical synthetic-adapter tests are not the launch policy.
- Payluk's published `claim-funds` operation still lacks the matching notification-
  first contract. Do not expose it as a safe notification request or invent a local
  countdown while awaiting that contract. No automatic financial write is added here.
- Shipbubble rider OTP/POD and support for our handover code remain pending provider
  confirmation. Delivery code issuance remains disabled; store-pickup codes and
  opening-hours rules remain unchanged. Later rider verification can be added as
  distinct evidence without rewriting the courier or buyer receipt history.

Buyer notice: “Your courier has marked this order as delivered. Please confirm
receipt or report a problem. If you do not respond, the seller may request payment
release. MartsPlaza will notify you when the seller’s claim is verified. Confirm receipt
or report a problem as soon as possible.” The order also explains that carrier delivery
alone does not start that period or release payment. Never display a deadline
unless it is backed by the provider notification record.

Deployment: apply migration `t02g20261206` before updated API/workers/frontend.
Restart API, shipping workers, notification workers and dispatcher together so the
new outbox event is recognized. Existing historical code-verified handovers remain
unchanged. Downgrade refuses to discard carrier delivery/linked receipt evidence.
