# Shipbubble address and quote preparation

The merchant flow now uses `/fulfilment/shipping` and `/api/v1/commerce/shipping` with test or live credentials. Test mode has a conditional notice; the old shipping-test URLs remain compatibility aliases. Booking and known-reference recovery are now implemented; see [booking and recovery](shipbubble-booking.md). Paid-order binding now follows [confirmed packing and checkout](shipbubble-packing-and-checkout.md); standalone preparations cannot replace a paid order’s saved parcel plan.

Shipbubble is the owner's selected shipping integration. This document records
address validation and rate-preparation foundations. The current merchant flow
also supports booking and known-reference recovery; the booking guide above is
the current authority for those features. Buyer checkout collects the frozen delivery fee through the commerce/payment integration. Courier booking, verified receipt and escrow release remain distinct authorities.

## Implemented boundary

The shipping module owns consent, merchant/store access, coverage, command replay,
expiry, account pacing and encrypted evidence. A preparation adapter translates
provider wire fields and exact prices into the common contract. Shipbubble URLs,
authentication and vendor field names stay in infrastructure. Future providers
implement that contract; business policy does not select a courier SDK directly.

- Address and rate commands commit a nonce/digest claim before provider POST.
  Duplicate commands return the original result; changed commands reject.
  Timeouts retain `unknown`, with no automatic billed POST retry.
- Names/email come from the authenticated merchant. Each form captures permission
  to share the supplied test address and phone. The current screen is a merchant
  planning tool, not a buyer-address book or proof of physical-store ownership.
- Private requests/results, contact details, provider references and rate tokens
  are encrypted with a dedicated rotating shipping keyring. Request and response
  encryption binds record, actor, store, credential scope and digest. A key or
  scope change cannot silently adopt old provider addresses into a new quote.
- Known results persist even if access is revoked during external I/O; the final
  read checks current ownership before disclosing anything. Another store cannot
  retrieve the operation or supply its address references to a quote.
- Shared database account leases and configurable pacing prevent concurrent
  provider requests. Categories have a ten-minute shared cache. HTTP controls also
  enforce cookie ownership, CSRF for mutations, strict input schemas, private
  responses and route/IP request limits. Preparation/category spans use fixed
  names without contact details or provider payloads as attributes.
- Address lifetime defaults to seven days; quote lifetime to fifteen minutes.
  Expired/current-scope addresses are checked before a new quote. Pickup dates
  must be within seven days; after 18:00 WAT, same-day preparation is rejected.
- Nigerian addresses are eligible nationwide by default. Empty city/state
  restriction lists mean no locality restriction. Optional nonempty lists can
  narrow operations without code changes. Eligibility does not guarantee a
  courier: actual serviceability and prices come from validated addresses and
  provider-returned quotes.
- Returned rates keep customer-listed amount, shipping-wallet debit and VAT as
  separate exact integer-kobo fields. No inferred zero, markup or rounded amount
  becomes financial authority. Pickup and merchant station-dropoff are distinct.
  Estimates stay estimates. Empty provider rate lists stay empty.

## Configure and run locally

Pull Backend and Frontend `development`. Keep existing port overrides.
In private Backend `.env.compose`, set:

```dotenv
MP_SHIPPING_PROVIDER=shipbubble
MP_SHIPPING_ENABLED=true
MP_SHIPBUBBLE_API_KEY=YOUR_SANDBOX_CREDENTIAL
MP_SHIPBUBBLE_API_BASE_URL=https://api.shipbubble.com/v1
MP_SHIPPING_ENCRYPTION_KEYS={"v1":"YOUR_BASE64_32_BYTE_KEY"}
MP_SHIPPING_ACTIVE_KEY_ID=v1
MP_SHIPPING_ALLOWED_CITIES=[]
MP_SHIPPING_ALLOWED_STATES=[]
```

Generate a dedicated key **once**, on your computer, if shipping has no keyring yet:

```sh
python3 -c 'import base64,json,secrets; print(json.dumps({"v1":base64.b64encode(secrets.token_bytes(32)).decode()}))'
```

Paste the JSON into the private keyring setting. Never replace existing keys that
protect saved preparations. API/worker processes sharing a database must share
this shipping keyring. Keep previous key IDs available when rotating. Do not reuse
Payluk or conversation keys. Nothing generated privately is included in Git.

Optional settings include `MP_SHIPPING_TIMEOUT_SECONDS` (default 20),
`MP_SHIPPING_API_MIN_INTERVAL_SECONDS` (2), `MP_SHIPPING_ADDRESS_TTL_SECONDS`
(604800), `MP_SHIPPING_QUOTE_TTL_SECONDS` (900) and `MP_SHIPPING_TIMEZONE`
(`Africa/Lagos`). Direct Python execution uses the same names without `MP_` in
`.env`. Production environment, production credentials and arbitrary API origins
are rejected by this sandbox implementation.

From Backend:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml build api
docker compose --env-file .env.compose -f compose.dev.yaml run --rm migrate
docker compose --env-file .env.compose -f compose.dev.yaml up -d --build api worker dispatcher frontend
```

Migration head for this slice is `t02c20261119a`. If Frontend runs separately,
rebuild/restart it from its updated repository instead. Do not remove DB volumes.
Private workspace configuration is enabled; those private values are not pushed,
so local configuration is still required.

## Merchant test journey

1. Sign in as a verified-email merchant with a store and complete account name.
   Open **Delivery and pickup → Test Shipbubble delivery options**, or go directly
   to `/fulfilment/shipping-test` on your frontend.
2. Read the sandbox notice and acknowledge permission to share test details and
   consume any provider validation credits. Both address validations use your
   account name/email and the supplied test contact phone.
3. Validate a labelled pickup address and a separate destination. Wait a few
   seconds between provider calls if the shared account is busy. Check the
   provider-formatted address rather than assuming the entered location matched.
   Provider geography outside the configured area is shown as needing review.
4. Select the accepted address labels and a category from the actual API. Enter
   a date, pickup versus station-dropoff, declared package item/value/weight,
   quantity and dimensions. Values are naira in the UI, kobo internally, weight
   in kg and dimensions in cm. Use accurate measurements.
5. Request test quotes. The cards show real returned sandbox choices and their
   separate prices/estimates. Explicit-charge booking controls now follow each saved quote; see the booking guide.
   Saved quotes reload from your owned encrypted records, not prototype data.
6. Refresh preparations to inspect saved results. If categories expire while the
   page is open, reload the page to obtain the current category list. A new quote
   requires current addresses and category data.

For contract testing we used public landmark addresses at Akure City Mall and
Deji's Palace. The provider classified these as Akure and Akure South; it classified
FUTA as Ifedore, which an earlier Akure-only configuration rejected. That
restriction has been removed from the default configuration: the marketplace
targets Nigeria nationwide. These observations do not verify
courier availability at a particular merchant's store. Do not use a real person's
contact details or place a booking without appropriate consent.

Successful commands disable repeated submissions until you deliberately start a
new validation/quote. A timeout may already have consumed validation credits;
check saved preparations before creating a different command. Unknown results
are not automatic retry permission. No fallback turns a missing fee into free
shipping or an unavailable courier into an available one.

## HTTP and verification

Authenticated merchant prefix: `/api/v1/commerce/shipping-test`.

- `GET /`: capability flags and up to 25 owned preparations.
- `GET /categories`: cached current package category choices.
- `POST /addresses`: strict consented, labelled address validation command.
- `POST /quotes`: strict package/date/service command using two owned references.
- `GET /operations/{ident}`: private owned operation state/result.

Identifiers are internal transport values. Screens select labels/addresses and
show courier/category names; provider tokens/codes are not displayed.
The optional real UI/API test is in `verification/test_shipping_preparation.py`
with `MARTSPLAZA_SHIPPING_BROWSER=1`. It uses an isolated migrated `backend_verify`
database, Redis DB15, a built sibling Frontend, unused ports 3011/8809 and synthetic
provider adapters. Real sandbox API evidence is recorded separately.

TTL prevents reuse; automatic archival/deletion of encrypted preparation history
is not implemented in this slice. Archival/retention and production identity,
privacy, reconciliation and operational acceptance remain live-launch work.
The new migration refuses to drop populated preparation evidence.

## Ordered remaining integration

1. **Booking acceptance follow-up:** selected-quote booking and known-reference
   recovery are implemented. Resolve the actual sandbox fee discrepancy and the
   provider contract for recovering a create timeout without a reference.
2. **Tracking acceptance and delivery evidence:** signed intake, deduplication,
   canonical jobs/polling and merchant tracking status are implemented; see
   [tracking and setup](shipbubble-tracking.md). Actual provider callback acceptance
   and order/verified-handover linkage remain. A carrier completion event cannot
   by itself release Payluk escrow.
3. **Buyer/order integration:** store-owned pickup origin, buyer-owned destination,
   authoritative per-product/package measurements, quote selection bound to frozen
   order terms and delivery allocation. The current Payluk checkout still
   excludes delivery fees; a supported provider-backed bridge is required.
4. **Cancellation/returns and funding:** verify cancellation limits, reverse-shipment
   window, charges/credits, claims, prepaid shipping-wallet cash flow while Payluk
   holds funds, and actual support/reconciliation rules.
5. **Live acceptance:** separately authorized real Nigerian lanes, courier availability,
   pickup/delivery/return trials, actual tariffs and insurance/product restrictions.
   Sandbox quotes are not production prices or an operational SLA.

Shipbubble is preferred; a GIGL partner listing is not a reason to expose a GIGL
service unless the relevant account/rate result actually offers it.
