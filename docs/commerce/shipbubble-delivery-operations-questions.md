# Shipbubble delivery operations clarification

Draft for the owner to send; no message has been sent. Updated 2 December 2026.
This concerns the remaining physical-delivery contract, not another request to
confirm the already demonstrated quote/booking/canonical-tracking APIs.

Hello Shipbubble team,

MartsPlaza automatically selects pickup courier services, creates the labels and
tracks the booked parcels. We now separate booking from actual collection, retain
canonical pickup evidence, and expose owned waybills. We need to complete the
seller → courier → buyer verification flow. Please clarify:

1. **Collection operations:** how does the selected courier receive and accept a
   pickup request, and which fields provide the assigned rider/contact and pickup
   window? How should the seller verify the collecting courier and match each
   physical parcel to its waybill, especially when a basket uses several labels?
2. **Doorstep OTP:** can the delivering rider verify a MartsPlaza-generated code?
   If the courier generates its own OTP, can the API securely expose it to the
   intended buyer and confirm its verification back to MartsPlaza? Which couriers
   support this, and is it mandatory/optional per booking? Please provide the
   exact request/response/event contract rather than assuming all couriers behave
   alike. We will not put the buyer's secret code in a waybill or delivery notes.
3. **Proof of delivery:** which API fields/events establish recipient verification
   and proof (such as signed receipt), separately from a generic completed status?
   How are delegated recipients, partial delivery and disputed delivery represented?
4. **Cancellation and returns:** the published cancel-label endpoint describes
   future scheduled shipments. How should we stop an already processed pending
   or confirmed pickup, handle an already collected parcel and request its return?
   What is the safe uncertain-response recovery/idempotency contract? Which exact
   canonical receipts show returned carrier charges and non-refundable costs?
   A cancelled status alone is not evidence that a wallet charge was returned.
5. **Waybills:** are downloadable URLs permanent or expiring, when are documents
   issued, which document/CDN hosts should we permit, and do all supported pickup
   couriers require printed labels or accept digital waybills?
6. **Webhook setup/signing:** where should the Test and Live URLs be configured
   for this merchant account? The owner currently sees no saved URL. Historical
   simulator requests nevertheless reached our development receiver. Logs on
   2 December at 06:35–06:50 UTC show eight requests missing x-ship-signature,
   all correctly rejected with HTTP 401. Please confirm the simulator signing
   contract and provide a signed sandbox delivery for acceptance. Our callback is
   https://api-dev.martsplaza.com/api/v1/integrations/shipbubble/webhook.

We preserve buyer handover/acceptance separately from courier tracking and Payluk
release. We can provide private sandbox shipment references through your support
channel if needed; API keys and buyer/merchant data are not included here.

Thank you.
