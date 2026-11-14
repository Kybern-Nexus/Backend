# Payluk checkout activation blocker — 2026-11-13

## Update — 2026-11-14

The checkout activation failure below is **resolved**. An explicit retry created
an opaque staging checkout session. Checkout summary returned HTTP 200 with
`provider=payluk-test-bank`; virtual account initialization returned HTTP 200,
`Payluk Test Bank`, a simulated account beginning with `99`, and ₦1,000 payable.
A single fenced Test Bank transfer returned HTTP 200. Checkout verification then
returned HTTP 200 with a payment ID; an independent secret-key merchant API read
confirmed the original escrow as `OPENED` / `ONGOING`, amount ₦1,000.

No real funds moved. The callback URL is not configured, so this is **not**
webhook-delivery evidence. No MartsPlaza order, stock or ledger was marked paid.
The merchant ID was unnecessary for collection; our current callback intake
still uses an explicit account-scope check. The canonical read still omitted
`merchantId` and `environment`; do not substitute the wallet ID.

The browser trust issue was fixed without disabling TLS, but the hosted checkout
browser wait timed out. Collection was exercised through the actual staging
page's published HTTP flow, not claimed as a passing browser test. Private
session, virtual-account and transfer details remain outside version control.
See [current collection evidence](../implementation/evidence/payluk-test-collection-2026-11-14.json).

Full application integration remains incomplete pending registered callbacks,
order/payment binding, approved consent/checkout UI and financial-policy acceptance.

## Historical activation failure — 2026-11-13

Full buyer payment integration was blocked at the following checkpoint.

## Reproduced response

The official `payluk-escrow-inline-checkout` SDK 0.3.0 in Chromium and an
equivalent direct request both reach the provider and receive:

```text
POST https://staging.live.payluk.ng/v1/checkout/session
HTTP 400
message: Merchant account is not active
```

Secret-key merchant/customer APIs work. Synthetic buyer/seller creation and
lookup succeeded, and one standard escrow is verified as `PENDING` /
`AWAITING_PAYMENT`. Its amount is ₦1,000 and returned **total escrow fee is ₦15**.
This is a quote, not settlement evidence or proof of how the fee is divided.
It differs from the documentation's 2% baseline; do not extrapolate a tariff,
tax treatment or MartsPlaza commission from it.

No session completed, no Test Bank transfer was sent, and no application order,
stock or ledger was marked paid. Dashboard/business activation does not prove
that the test checkout merchant/public-key mapping is active.

Chromium used TLS verification, the environment's existing proxy CA and the
integrity-verified official npm artifact. An initial cloud certificate-store
problem was resolved before the provider's HTTP 400 was observed. No certificate
verification bypass was used.

## Message to Payluk support

> We are integrating MartsPlaza, a product of Kybern Nexus Limited, using test
> credentials. Merchant/customer APIs and standard escrow creation/lookup work.
> Your official checkout SDK 0.3.0 and the equivalent direct
> `POST https://staging.live.payluk.ng/v1/checkout/session` both return HTTP 400,
> `Merchant account is not active`, before a test payment can start.
>
> Please check/activate merchant checkout for our test publishable key and confirm
> it is linked to the correct business account. Please provide the merchant
> identifier/type and a current sandbox webhook payload: balance/escrow reads do
> not expose the numeric merchant ID described in the docs. We can provide the
> test publishable key and synthetic escrow reference through your support
> channel; no secret key is needed in a ticket.
>
> A ₦1,000 standard escrow returned ₦15 total fee. Please confirm the account's
> test/live fee schedule and how merchant commission is represented.

Then address the policy matrix in [the owner briefing](payluk-owner-briefing.md):
merchant-specific waivers, commission reversals, item/quantity isolation,
receipt-controlled release, delivery settlement and buyer-bank refunds.

## Reproduce safely

```sh
venv/bin/python scripts/check_payluk_staging.py --env-file payluk.staging.env
venv/bin/python scripts/verify_payluk_customers.py --env-file payluk.staging.env --create-fixtures
venv/bin/python scripts/probe_payluk_escrow.py --env-file payluk.staging.env
venv/bin/python scripts/verify_payluk_checkout.py --env-file payluk.staging.env
```

Use `.venv/bin/python` where applicable. Run probes separately and respect rate
limits. Existing fixtures/escrow are reused. New journals derive stable synthetic
identities from the public key, so engineers can look up the same test customers;
older journals retain their profiles. Only `example.invalid` emails are used.
No BVN or real bank details are submitted.

Checkout returns `merchant_inactive` and exit code 2. Opaque tokens remain in the
ignored owner-only fixture journal. Unknown outcomes are not blindly retried;
do not delete the journal to bypass submission fences.

After Payluk confirms activation, retry the known rejection explicitly:

```sh
venv/bin/python scripts/verify_payluk_checkout.py --env-file payluk.staging.env --retry-after-activation
```

This does not retry uncertain submissions or send a Test Bank transfer. Configure
the return origin using `--return-origin`; the transport rejects a different
redirect origin.

## Remaining acceptance

After activation: confirm merchant scope/public callback; exercise SDK/Test Bank;
accept the financial contract; implement and verify order-to-escrow quotes,
captured-payment binding, approved consent/checkout UI, and release/refund/
withdrawal/statement adapters. Read-only reconciliation and session transport do
not complete those financial workflows. Unsupported funds capabilities stay off.
