# Payluk sandbox: owner testing guide

Current configuration: [shared Payluk runtime](payluk-runtime-configuration.md). Historical staging/test-only descriptions below record earlier validation; they do not define a separate production implementation.

Updated 18 November 2026. Pull **both Backend and Frontend development branches**.
This enables test-key experimentation, not production payments. No real money
moves through Payluk Test Bank. Use separate buyer and merchant test accounts.
Seller release/commission/withdrawal contract acceptance is still pending.

## 1. Local configuration and startup

Keep your existing ports. In Backend `.env.compose`, retain your private
`MP_PAYLUK_SECRET_KEY=sk_test_...`, `MP_PAYLUK_PUBLIC_KEY=pk_test_...`, profile
binding key, encryption keyring and active key. Do not replace or regenerate an
existing encryption key: earlier encrypted evidence must remain readable.
The merchant scope discovered from your signed test callback is `5704925620`;
set `MP_PAYLUK_MERCHANT_ID` to that value for this account. Do not use a wallet ID.
Set:

```dotenv
MP_PAYLUK_SANDBOX_CHECKOUT_ENABLED=true
MP_PAYLUK_STAGING_ONBOARDING_ENABLED=true
MP_PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED=false
MP_PAYLUK_STAGING_WEBHOOK_ENABLED=true
MP_PAYLUK_STAGING_RECONCILIATION_ENABLED=true
MP_PAYLUK_STAGING_CAPTURE_ENABLED=true
MP_PAYLUK_STAGING_APPLY_ENABLED=true
MP_PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED=true
MP_PAYLUK_STAGING_COMMISSION_POLL_ENABLED=true
MP_PAYLUK_STAGING_BUYER_WALLET_ENABLED=true
MP_PAYLUK_STAGING_SELLER_BANK_ENABLED=true
MP_PAYLUK_STAGING_REVIEW_ENABLED=true
```

The API and checkout hosts must remain `https://staging.api.payluk.ng` and
`https://staging.live.payluk.ng`. The official checkout script is configured as
`PAYLUK_CHECKOUT_WIDGET_URL` (Compose override `MP_PAYLUK_CHECKOUT_WIDGET_URL`),
validated against the official SDK script. Live keys and production environment
are rejected by this sandbox integration. `FRONTEND_URL` must be your actual
localhost frontend origin for checkout return URLs. Use localhost for local
browser testing; HTTPS is required for a remote origin.

For direct Python execution, use the same names **without `MP_`** in `.env`.
Private cloud workspace settings were updated; private files are never pushed,
so you must apply these settings locally.

From Backend, build the new API image, run the migration, then recreate the app
processes so they all load the same flags:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml build api
docker compose --env-file .env.compose -f compose.dev.yaml run --rm migrate
docker compose --env-file .env.compose -f compose.dev.yaml up -d --build api worker dispatcher frontend
```

The latest migration is `c03r20261118r`. PostgreSQL, Redis and RabbitMQ must be
running. The API, worker and dispatcher are all required for durable verification
and order updates. If your frontend runs outside Compose, rebuild/restart it from
the updated Frontend repository instead. Do not delete database volumes.

Restart your HTTPS tunnel when needed, then put its **full webhook URL** in
Payluk's **Test** API/webhook settings:

```text
https://YOUR-CURRENT-TUNNEL/api/v1/integrations/payluk/staging/webhook
```

The earlier `trycloudflare.com` address is temporary; do not assume it survives
restarts. An unsigned test POST returning 401 proves reachability/rejection, not
successful signed webhook handling. Test events may not appear on Payluk's
live-only webhook log page.

## 2. Merchant preparation

1. Sign in as a verified merchant with a store and a published, available product.
2. Configure a physical pickup location and listed opening hours, then enable
   pickup. Use an order with no delivery fee for the first checkout.
3. Open `/payments/test` on your frontend. Read and accept the sandbox/profile
   data-sharing notice. Enter a valid Nigerian phone number if asked, then select
   **Set up Payluk test profile**. First name, last name, verified email and phone
   are required. The backend shares these fields with Payluk only after consent.
4. Wait for **Your Payluk test profile is ready**. This is customer/profile setup,
   not KYC approval or a verified-store badge. A busy response means wait before
   retrying. An uncertain create is looked up; it is never blindly recreated.
5. You can also inspect `/seller/payouts` for bank resolution/confirmation and
   `/seller/proceeds` for actual order/accounting projections. Bank name resolution
   and owner confirmation do not authorize withdrawals.

## 3. Buyer checkout and simulated payment

1. Use a different verified buyer account; self-purchase is rejected. Complete
   `/payments/test` profile setup and consent for that account too.
2. Add **one order line** from the prepared store, with a total of at least
   **₦1,000**. Choose pickup during the store's opening hours. Do not apply store
   credit for this initial sandbox checkout. Multiple quantities on the same
   line are possible; independent partial-quantity refunds remain unaccepted.
3. Review and place the unpaid order. Open its order detail page under `/orders`.
4. In **Payluk test payments**, accept the test notice and select **Prepare test
   payment**. This creates one fenced test escrow. Wait at least six seconds
   between provider phases, then select **Continue test checkout** when prompted.
5. The next phase reads the exact seller-scoped escrow and its returned aggregate
   fee, rechecks order availability, and binds one application payment attempt.
   A further continue prepares the checkout session. Select **Open Payluk test
   checkout** to launch the official widget with the backend-issued session.
6. Choose **Payluk Test Bank**. Use only its simulated funding controls. Do not
   send a real transfer to any account or use live keys. Follow the Test Bank
   instructions displayed by Payluk for the simulated account/payment.
7. Close the widget and use **Refresh payment status**. A widget success callback
   only refreshes the page; it cannot mark the order paid. The worker must read
   the canonical escrow and original payment transaction and coordinate order,
   inventory and ledger once. Pending checks may take several minutes (default
   pending recheck interval is 300 seconds). Do not pay again while pending.
8. Verify the buyer order becomes paid only after canonical confirmation, and
   the merchant sees the order with the correct items. Verify stock changes once.

Sandbox accounting uses Payluk's returned aggregate escrow fee and explicitly
assumes zero additional buyer/seller taxes. It does **not** prove the provider-only
fee split, exact launch commission collection, waiver routing or tax treatment.
The local 5% commission projection is not evidence of a Payluk commission transfer.
No launch fee policy is changed by this test assumption.

## 4. Additional flows you can exercise

| Test | Where / expected result | Limit |
| --- | --- | --- |
| Resume checkout / refresh browser | Same order reuses its persisted escrow and session | Unknown submissions are held for review; no repeat financial POST |
| Duplicate signed notifications | Same bound payment remains applied once | Do not forge unsigned browser payment claims |
| Missing webhook | Worker capture/polling reads the bound escrow and original transaction | Keep worker/dispatcher running; pending is not payment success |
| Availability changes | Unavailable stock blocks preparation; stock lost after funding requires recovery | Payment success cannot invent stock |
| Unpaid cancellation | Buyer order cancellation | No refund needed for an unfunded order |
| Paid cancellation/full held-escrow refund | Buyer order cancellation/dispute flow; then buyer wallet | Only supported full held-escrow refund path; provider may reject unsupported states |
| Refund disclosure | Buyer sees exact voluntary deductions and confirms them; seller-fault entitlement remains full | Fee split/finality still needs partner acceptance |
| Buyer wallet and bank setup | `/account/wallet`: provider-held credit, bank resolution/confirmation, fee quote/consent | Empty wallet is expected before a verified refund; no fabricated balance |
| Buyer bank withdrawal | Wallet-funded request, minimum bank amount ₦1,000 plus confirmed fee | Staging may acknowledge intent without a final bank outcome; do not call it paid out until verified |
| Seller bank setup | `/seller/payouts`: consent, bank name resolution, confirmation | Does not approve KYC or enable seller withdrawal |
| Return/dispute UI | Buyer order and merchant case workflow | Local dispute hold is not a confirmed remote Payluk freeze |
| Optional same-store credit | Eligible seller-owed protected-refund shortfall | Not cash; redeeming it through this new Payluk checkout is deliberately blocked pending supported provider handling |

For a seller-fault refund, any uncredited fee shortfall remains owed. Do not mark
it resolved merely because a wallet credit exists. Below-minimum transfers are
not silently forfeited. Bank withdrawal fees are separate from original fees.

## 5. Not testable end to end yet

- Real-money/live payments, live bank receipt or production financial finality.
- Seller release, exact per-sale commission transfer/waiver routing and merchant
  bank withdrawals: actual Payluk adapters remain blocked on their response.
- Multi-line/multi-escrow collection, delivery charges, custom tax calculations and
  independent item/partial-quantity financial settlement through checkout.
- Provider-approved KYC/bank ownership/payout eligibility and production limits.
- Protected below-minimum cash fee supplements, partial refunds or refunds after
  release unless Payluk confirms and we implement their exact supported contract.
- Proof that MartsPlaza dispute/receipt timing prevents an independent Payluk
  claim/release. Current local controls are not a remote custody guarantee.

## 6. Troubleshooting and reporting

- **No test-payment panel:** confirm both repos are updated, you are signed in,
  the sandbox flag is loaded in API, and the frontend was rebuilt.
- **Profile required:** check both actors, email verification, first/last names
  and valid phone. Changing a bound identity needs review; do not delete mappings.
- **Continue shortly / busy:** respect shared API pacing. No new financial POST
  is needed. Twelve user requests per minute are allowed by the sandbox route.
- **Unknown/submitting/review:** stop repeating payment attempts. Retain the order
  and report the time and displayed order number; no raw IDs or secrets needed.
- **Paid at Payluk but pending locally:** check worker/dispatcher health, current
  tunnel, signed intake and canonical reads. Never manually set `paid` in SQL.
- **Widget does not load:** inspect browser errors/connectivity to the official
  checkout script. Reopening an existing session is different from creating a
  new charge, but always check the order before trying again.

Share the displayed order number, scenario, timestamp, expected result, actual
message and screenshot. Omit cookies, keys, full bank details, session tokens and
raw financial payloads. Record whether the observation came from our UI, Payluk
Test Bank, canonical API verification or a final bank result.
