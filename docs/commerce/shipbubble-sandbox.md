# Shipbubble sandbox onboarding

Update: address/rate preparation and the merchant screen are now implemented.
Use [the preparation guide](shipbubble-preparation.md) for configuration and testing.
The discovery observations below remain read-only access evidence.

The owner supplied a sandbox credential. It is stored only in private Backend
`.env`, `.env.compose` and `shipbubble.staging.env` files, mode 0600. They are
ignored by Git. Raw account responses are under ignored `var/private/shipbubble/`.
No secret, wallet balance or account payload is included in public evidence.

## Verified access

Actual authenticated read-only probes succeeded for:

- `GET /v1/shipping/couriers`: HTTP 200, successful list of three sandbox entries.
- `GET /v1/shipping/wallet/balance`: HTTP 200, successful account response.

These confirm API access, not live carrier availability, Akure coverage, a live
wallet balance, delivery price, real pickup or booking success. The sandbox
entries must not become live courier listings in MartsPlaza.

No address validation credit was spent, wallet funded or shipment booked. The
booking adapter is not activated; the current Payluk checkout still excludes
platform-delivery fees pending actual shipping quote integration.

## Repeat the read-only check locally

After pulling, put the sandbox credential in your private Backend `.env`:

```dotenv
SHIPBUBBLE_API_KEY=YOUR_SANDBOX_CREDENTIAL
SHIPBUBBLE_API_BASE_URL=https://api.shipbubble.com/v1
```

Use the `sb_sandbox_` credential generated in Shipbubble, not `sb_prod_`.
Then run from Backend:

```sh
chmod 600 .env
.venv/bin/python scripts/check_shipbubble_sandbox.py --env-file .env
```

For this workspace, `shipbubble.staging.env` can be supplied instead. Private
files are not pushed, so the credential must be set locally. Compose's
`MP_SHIPBUBBLE_API_KEY` is stored for future adapter configuration; this probe
uses the non-prefixed key and does not enable any application booking path.

The tool permits only two GET endpoints at the official HTTPS API origin. It
rejects production credentials and redirects, bounds response size/time, and
prints access/status counts without provider response bodies or monetary data.
A successful check exits 0, failed access exits 1, and invalid private config
exits 2. All operations are read-only; no automatic retries or funding occurs.

## Original onboarding sequence (address/rate preparation now implemented)

1. Add a configurable shipping adapter and isolated persisted address/quote
   workflow. Capture permission to share merchant/buyer names, contact details and
   addresses. Address validation is a billable operation after included credits;
   do not create test contacts from real users without their consent.
2. Validate synthetic sandbox addresses and request package-specific rates.
   Persist package weight, dimensions, category/value, origin, destination,
   selected service, exact fees/currency and quote expiry. Distinguish pickup
   from station dropoff. Sandbox rates do not prove live Akure serviceability.
3. Wire backend-owned quote selection into checkout while preserving per-store
   ordering and delivery allocation. The current limited Payluk checkout does
   not yet accept these delivery charges; this needs a separate supported bridge.
4. Implement one-submit booking/recovery, signed durable webhook intake, canonical
   tracking and the sandbox event simulator. Verify cancellation/return limits
   and delivery evidence before mapping them to buyer receipt/release rules.
5. Confirm live Akure merchant pickup, actual prices, wallet debit/prefund terms,
   marketplace/shipping-only account rights, restricted goods, claims and support.
   Obtain separate owner authorization before real spending, wallet funding or
   actual trial shipments.

The [comparison and open questions](../research/shipbubble-vs-gigl-2026-11-18.md)
remain current. No final GIGL removal or live provider activation is implied.
Payluk items 3/4 remain blocked/pending; item 5 full financial acceptance remains
in progress. A working shipping key does not change those gates.

Official references: [authentication](https://docs.shipbubble.com/get-started/authentication),
[couriers](https://docs.shipbubble.com/api-reference/couriers/view-courier-integrations),
[wallet](https://docs.shipbubble.com/api-reference/wallet/get-shipping-wallet-balance).
