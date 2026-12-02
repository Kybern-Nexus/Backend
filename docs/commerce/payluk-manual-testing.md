> **28 November launch update:** the owner verified the normal non-waived test
> purchase, pickup/handover, seller release and successful payout, with both fee
> deductions. See [accepted scope and remaining focused checks](payluk-launch-closeout.md).
> Advanced refund financing cases are deferred post-launch; preserve pending
> entitlements. For the remaining basic refund check, use sections 3/4 below and
> record actual wallet credit and separate withdrawal, rather than a quote alone.

# Payluk owner testing guide — shared runtime

Current configuration: [shared Payluk runtime](payluk-runtime-configuration.md). This guide uses test credentials through the same customer workflow as live deployments; it does not approve live financial terms.

Updated 26 November 2026. See the [confirmed capabilities and approved policy changes](payluk-meeting-confirmations-2026-11-26.md); existing code is not yet claimed to implement every new path. Pull **both Backend and Frontend development branches**.
This enables test-key experimentation, not production payments. No real money
moves through Payluk Test Bank. Use separate buyer and merchant test accounts.
Supported existing release/withdrawal tests retain their evidence. The adopted
24-hour request/notice, item isolation, actual waiver and refund funding changes
need application alignment and focused acceptance, not another blanket provider reply.

## 1. Local configuration and startup

Keep your existing ports. In Backend `.env.compose`, retain your private
`MP_PAYLUK_SECRET_KEY=sk_test_...`, `MP_PAYLUK_PUBLIC_KEY=pk_test_...`, profile
binding key, encryption keyring and active key. Do not replace or regenerate an
existing encryption key: earlier encrypted evidence must remain readable.
The merchant scope discovered from your signed test callback is `5704925620`;
set `MP_PAYLUK_MERCHANT_ID` to that value for this account. Do not use a wallet ID.
Use the neutral names below; old STAGING/SANDBOX names remain compatibility
aliases. Do not define both naming conventions with conflicting values. Set:

```dotenv
MP_PAYLUK_CHECKOUT_ENABLED=true
MP_PAYLUK_ONBOARDING_ENABLED=true
MP_PAYLUK_WEBHOOK_DISCOVERY_ENABLED=false
MP_PAYLUK_WEBHOOK_ENABLED=true
MP_PAYLUK_RECONCILIATION_ENABLED=true
MP_PAYLUK_CAPTURE_ENABLED=true
MP_PAYLUK_APPLY_ENABLED=true
MP_PAYLUK_SETTLEMENT_POLL_ENABLED=true
MP_PAYLUK_COMMISSION_POLL_ENABLED=true
MP_PAYLUK_BUYER_WALLET_ENABLED=true
MP_PAYLUK_SELLER_BANK_ENABLED=true
MP_PAYLUK_REVIEW_ENABLED=true
```

The API and checkout hosts must remain `https://staging.api.payluk.ng` and
`https://staging.live.payluk.ng`. The official checkout script is configured as
`PAYLUK_CHECKOUT_WIDGET_URL` (Compose override `MP_PAYLUK_CHECKOUT_WIDGET_URL`),
validated against the official SDK script. Matching live keys/endpoints use the
same implementation; they require actual accepted financial terms and launch
configuration, not a second integration. Keep test keys/endpoints for this guide.
`FRONTEND_URL` must match your real frontend origin for return URLs. Use your
configured local origin for local testing; HTTPS is required for a remote origin.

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

The migration service applies `alembic upgrade head`; do not stop at an older
provider migration copied from historical instructions. PostgreSQL, Redis and RabbitMQ must be
running. The API, worker and dispatcher are all required for durable verification
and order updates. If your frontend runs outside Compose, rebuild/restart it from
the updated Frontend repository instead. Do not delete database volumes.

Restart your HTTPS tunnel when needed, then put its **full webhook URL** in
Payluk's **Test** API/webhook settings:

```text
https://YOUR-CURRENT-TUNNEL/api/v1/integrations/payluk/webhook
```

The earlier `trycloudflare.com` address is temporary; do not assume it survives
restarts. An unsigned test POST returning 401 proves reachability/rejection, not
successful signed webhook handling. Test events may not appear on Payluk's
live-only webhook log page.

## 2. Merchant preparation

1. Sign in as a verified merchant with a store and a published, available product.
2. Configure a physical pickup location and listed opening hours, then enable
   pickup for the first checkout. A later one-line test may use a known quoted
   MartsPlaza delivery charge; pooled multi-line and store-credit payment remain
   rejected by the current adapter.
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
| Refund disclosure | Buyer sees exact voluntary deductions and confirms them; seller-fault entitlement remains full | Use the approved fee split; retained-commission and supported seller-funding paths have local acceptance, with actual provider exercises separately recorded |
| Buyer wallet and bank setup | `/account/wallet`: provider-held credit, bank resolution/confirmation, fee quote/consent | Empty wallet is expected before a verified refund; no fabricated balance |
| Buyer bank withdrawal | Wallet-funded request, minimum bank amount ₦1,000 plus confirmed fee | Staging may acknowledge intent without a final bank outcome; do not call it paid out until verified |
| Seller bank setup | `/seller/payouts`: consent, bank name resolution, confirmation | Bank-only eligibility is assessed from current evidence; this is not identity/CAC approval or a bank receipt |
| Supported seller release/payout | Receipt for the supported complete standard escrow; merchant proceeds fee quote and explicit withdrawal confirmation | Exact canonical outcomes are mandatory; partial scope, fee/net conflict and company commission routing may remain under review |
| Return/dispute UI | Buyer order and merchant case workflow | Local dispute hold is not a confirmed remote Payluk freeze |
| Seller-funded original-fee or after-release refund | `/seller/proceeds` or `/seller/payouts`: review the actual transfer fee, confirm once, then check the original buyer wallet | Requires an approved original-fee shortfall or verified buyer-confirmed released sale, eligible funds and current worker/dispatcher; [detailed test flow](payluk-refund-funding.md). New canonical receipt shapes need provider acceptance; unknown outcomes remain held. |
| Optional same-store credit | Eligible seller-owed protected-refund shortfall | Not cash; redeeming it through this new Payluk checkout is deliberately blocked pending the local payment/credit integration |

For a seller-fault refund, any uncredited fee shortfall remains owed. Do not mark
it resolved merely because a wallet credit exists. Below-minimum transfers are
not silently forfeited. Bank withdrawal fees are separate from original fees.

## 5. Not testable end to end yet

- Real-money/live payments, live bank receipt or production financial finality.
- Exact per-sale commission transfer/waiver routing and unsupported partial
  release/funding. Supported release and bank-payout adapters already exist;
  their full current provider/bank acceptance is still incomplete.
- Multi-line/multi-escrow collection, store-credit payment, custom tax calculations and
  independent item/partial-quantity financial settlement through checkout.
- Changed local bank/failure/custody mappings and unconfirmed plan/capacity limits. Bank
  resolution/confirmation is the approved launch eligibility policy; extra
  identity/CAC checks are not Payluk's universal withdrawal requirement.
- Physical-return shortfall financing, unresolved hard financial holds and ongoing
  held-escrow item split execution. Approved no-return refunds after withdrawn
  original proceeds can now use other eligible merchant proceeds, with financial
  review clearing only after verified buyer cash. Approved buyer-confirmed post-release whole or
  partial-quantity cash refunds now have a merchant flow to exercise, including
  seller-funded retained commission; actual provider acceptance is still unrecorded.
- The new seller-requested Payluk notification/24-hour release path and exact
  item-isolation mapping. Current three-day local checks are not the adopted process.

## 6. Troubleshooting and reporting

- **No test-payment panel:** confirm both repos are updated, you are signed in,
  the configured checkout flag is loaded in API, and the frontend was rebuilt.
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

## Focused remaining basic-refund exercise — 28 November

The normal non-waived purchase/pickup/payout journey is already owner-verified.
For a fresh refund check, use a separate single-line test order that has been paid
but not dispatched, handed over or released. As the buyer, request paid-order
cancellation through its order page. Complete any merchant response required by
the displayed cancellation state. Review the exact retained Payluk processing
charge and net wallet refund; collected commission must not be invented on this
unreleased order. Confirm the refund breakdown once.

Allow the worker to reconcile the original escrow and actual buyer credit. Check
the order refund progress and `/account/wallet`; a pending operation or expected
refund alone must not increase available cash. Resolve and confirm the buyer's
bank account, request a supported withdrawal of at least ₦1,000, review its fresh
fee and total debit, then confirm once. Verify the final provider outcome and
remaining wallet balance; refresh each page to confirm persistence. Keep only the
public order reference and sanitized amounts/statuses as test evidence. Test keys
cannot prove actual bank receipt. Do not retry uncertain financial writes outside
the application's existing recovery flow.

### Payluk receipt and release clock

Payluk orders no longer display or use the old three-day automatic release
review clock. Verified handover and buyer receipt confirmation remain separate.
Confirm receipt explicitly to exercise the accepted buyer-confirmed release
path. Seller-silence release is not yet exposed: its documented API clock differs
from the meeting's request/notification process. See the
[exact contract gap and safeguards](payluk-seller-claim-contract.md). Do not call
buyer confirmation as the seller or bypass it by editing local deadlines.
