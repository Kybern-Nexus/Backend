# Payluk interactive sandbox checkout — 18 November 2026

Base: Backend `1097d07`, Frontend `06cfb44`. This evidence is for application
wiring and sandbox enablement, not accepted launch financial capabilities.

## Implementation boundary

- Default-off `PAYLUK_SANDBOX_CHECKOUT_ENABLED`, with settings validation requiring
  onboarding, signed webhooks, canonical capture/application and settlement polling.
  Existing strict Payluk test-key/staging-origin and nonproduction guards apply.
- Cookie-authenticated, CSRF-protected, rate-limited profile consent and checkout
  commands. Browser input cannot specify fee, amount, seller, token or paid state.
- One durable pre-attempt escrow claim per owned order; the create fence commits
  before the only provider POST. Changed identity/context and unknown submissions
  cannot start another escrow. Quote reads honor the account budget/cooldown.
- A canonical seller-scoped response supplies the actual aggregate sandbox fee.
  Additional buyer/seller taxes are explicitly zero sandbox assumptions. This is
  not acceptance of provider-only fee split, launch tax or commission routing.
- Canonical quote checks, one application attempt and sealed create provenance
  commit together; existing session/capture and stock/ledger coordination are
  reused. A browser callback never marks the order paid.
- One line, no delivery fee or store credit, minimum ₦1,000. Local identity
  mappings must already be consented and verified for both buyer and merchant.
- The new escrow record prevents unpaid retention deleting unresolved provider
  evidence. Migration `c03r20261118r` refuses populated downgrade.
- Private cloud settings were enabled for the owner's previously discovered test
  account scope. Private env files are ignored and not part of either commit.

## Verification

The earlier combined regression passed 188 checks with one optional browser skip.
The new sandbox browser journey subsequently passed separately through real
cookie sessions, CSRF, Next.js UI, HTTP endpoints and PostgreSQL. It uses synthetic
provider adapters and an intercepted widget script, explicitly triggers a widget
callback, and verifies the order remains pending. It does not claim a new actual
Payluk Test Bank collection or real widget/bank acceptance.

Production frontend build, TypeScript and focused component lint passed. The UI
reuses the inspected approved buyer-orders/checkout handoff and existing card,
notice, button and explicit acknowledgement patterns. The test-only panel is a
functional extension, not a separately approved prototype screen. Desktop and
390px mobile screenshots are private validation artifacts.

The final focused sandbox and existing checkout-order suite passed **31 checks**,
including the browser case and the new concurrency/retention cases. A final retention-projection/order recheck also passed **22 checks**. Fresh schema
upgrade and the empty downgrade/re-upgrade also passed. Earlier broader
regressions passed **188 checks with one optional browser skip**. A fixture-only
rename initially attempted to change an already immutable order; the guard
correctly rejected it. The fixture now names the store before checkout creation.

Fresh actual Payluk read-only account/customer probes returned HTTP 200 on both
checks; the probe reports payment execution disabled because it submits no funds.
Tracker/release mapping, Compose validation and focused lint/type checks passed. No live or new actual-provider financial submission was executed
as part of these synthetic application checks.

## Owner handoff

[Manual testing guide](../../commerce/payluk-manual-testing.md) contains local
configuration, rebuild/migration, profile setup for both actors, order/payment
steps, refund/wallet/bank checks, troubleshooting and an explicit unavailable
list. Local enabling is required after pulling because private env files are not
pushed. Item 3 remains blocked on actual seller-release/routing/payout contracts;
item 4 awaits Payluk's response; full item 5 provider lifecycle is not complete.
