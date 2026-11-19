# Payluk runtime configuration

The same onboarding, checkout, notification, verification, polling and refund
code serves both provider environments. Configure matching credentials and URLs:

| Setting | Test | Live |
| --- | --- | --- |
| `PAYLUK_SECRET_KEY` | `sk_test_…` | `sk_live_…` |
| `PAYLUK_PUBLIC_KEY` | `pk_test_…` | `pk_live_…` |
| `PAYLUK_API_BASE_URL` | `https://staging.api.payluk.ng` | `https://api.payluk.ng` |
| `PAYLUK_CHECKOUT_BASE_URL` | `https://staging.live.payluk.ng` | `https://live.payluk.ng` |

In Compose, use the corresponding `MP_` variables in the ignored `.env.compose`.
`MP_PAYLUK_MERCHANT_ID` must identify the configured provider account. Configure
API, worker and dispatcher consistently and recreate them after changing values.
Mixed keys or endpoints are rejected before provider requests. Test and live
records remain separate, including when an account uses the same merchant ID.

The canonical customer API is `/api/v1/commerce/payluk`; the canonical webhook is
`/api/v1/integrations/payluk/webhook`. Existing `/commerce/payluk-test` and
`/integrations/payluk/staging/webhook` URLs remain compatibility aliases to the
same handlers. Existing dashboard callbacks therefore do not need an urgent
change. Use the canonical URL for new configuration.

Feature flags use neutral names: `PAYLUK_CHECKOUT_ENABLED`,
`PAYLUK_ONBOARDING_ENABLED`, `PAYLUK_WEBHOOK_ENABLED`,
`PAYLUK_RECONCILIATION_ENABLED`, `PAYLUK_CAPTURE_ENABLED`,
`PAYLUK_APPLY_ENABLED`, `PAYLUK_SETTLEMENT_POLL_ENABLED`,
`PAYLUK_COMMISSION_POLL_ENABLED`, `PAYLUK_BUYER_WALLET_ENABLED`,
`PAYLUK_SELLER_BANK_ENABLED` and `PAYLUK_REVIEW_ENABLED`. Previous
`STAGING_`/`SANDBOX_` environment names are accepted for compatibility; use one
naming convention per environment file. Internal compatibility attribute names
do not select the provider environment.

The checkout UI and provider widget are shared. Only the test-mode notice and
matching publishable key change with provider mode. Browser callbacks never
confirm payment. Canonical reads and durable workers do that in both modes.
Read-only discovery scripts and Test Bank helpers remain intentionally test-only.

## Existing acceptance limits

Changing credentials does not settle the outstanding Payluk contract questions.
`PAYLUK_FINANCIAL_TERMS_ACCEPTED` defaults to false and gates live checkout until
the fee/tax contract for the implemented quote is accepted. It is a deployment
configuration requirement, not an alternative adapter. Leave it false while
awaiting the partner reply. Test quotes retain the provider's aggregate fee and
simulate zero additional taxes; this does not establish the live tax contract.

Checkout currently supports one order line, no delivery fee or store credit, and
the configured provider minimum. Unsupported multi-item and delivery collection
remain rejected in both modes. Actual seller release, commission initiation and
merchant payouts still need the agreed provider contract and implementation.
Do not claim those operations are enabled by switching keys.

Apply [local migrations](local-provider-migrations.md) before testing. Preserve
encryption keys and historical records. Scope changes never adopt old customers,
reuse uncertain writes, or convert test balances into live cash.
