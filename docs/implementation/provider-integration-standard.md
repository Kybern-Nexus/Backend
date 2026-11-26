# Provider integration standard

Owner requirement, 19 November 2026: integrations must use the production
application flow while development uses test credentials. Going live changes
credentials and deployment configuration, not business logic or screens.

This standard applies to Payluk, Shipbubble and every future provider.

- Use one adapter and domain workflow for both environments. Infer provider mode
  from validated credentials and reject mismatched key pairs or endpoints.
  Keep endpoints configurable within reviewed provider origins; never forward
  credentials to arbitrary hosts or redirects.
- Use the same customer screens, API contracts, validation, durable jobs,
  reconciliation and recovery in test and live mode. A test-mode banner may
  explain simulated outcomes; it must not introduce a separate customer flow.
- Persist the originating environment, merchant account and credential scope
  on financial and shipping records. Never reinterpret historical test records
  as live when credentials change. Jobs and webhooks must enforce that boundary.
- Preserve submitted operations, idempotency claims, encrypted evidence and
  outstanding obligations during migration. Never replay uncertain writes.
- Apply explicit consent, exact money, authorization, webhook authentication,
  observability and recovery in both modes. Do not bypass them for test keys.
- Mock transports belong in automated tests, never as a successful fallback in
  application runtime. Unavailable capabilities must return truthful outcomes.
- Keep diagnostics explicitly read-only or test-only when that is their purpose;
  they must not become a second implementation of customer transactions.
- Validate shared workflows in both configured modes with synthetic transports,
  plus actual test-provider acceptance. Live account approval, secrets, domains,
  funding and provider contract acceptance are deployment prerequisites, not
  reasons to rebuild the integration. Do not claim live acceptance from mocks.

## Current correction register

The findings below track the environment correction independently from provider capability acceptance.

Validated foundation, 19 November: `PaylukConfig` now validates matching test/live
key pairs and selects the documented API and checkout origins. The shared HMAC
parser checks the configured environment rather than a literal test value.
Explicit diagnostic `StagingConfig` remains test-only. Operational services now use the shared runtime configuration. Legacy class/flag
attribute names remain compatibility details, not mode selectors. Financial
capability acceptance remains separate from this environment correction.

Validation: 58 focused credential/webhook/diagnostic checks passed. A separate
disposable PostgreSQL run passed fresh upgrade to head, empty shipping migration
rollback/reapply, and 76 Payluk persistence/configuration/webhook checks. These
checks do not establish production financial acceptance. Local upgrade steps:
[provider migrations](../commerce/local-provider-migrations.md).

Further validated progress: the additive `c03s20261119c` migration permits
explicit `test` and `live` records in customer bindings, webhook intake, order
bindings, escrow submissions and wallet credits. Existing rows are unchanged;
unique constraints still separate environments. Downgrade refuses to proceed
when live records exist. Payment evidence and wallet credit/withdrawal validators
now accept an expected environment and reject evidence from the other mode.
Legacy encrypted test payment contexts retain their original serialization.

The expanded PostgreSQL payment/binding/wallet suite passed 146 checks. A further
12-check run passed the live-record rollback guard and both-mode evidence
validation. Fresh migrations and empty rollback/reapply passed in both runs.
Runtime propagation and the shared customer UI have subsequently been implemented;
see the current runtime configuration guide. Live checkout remains gated by the
financial contract acceptance setting, not by an alternative implementation.

| Provider | Finding | Required correction / acceptance |
| --- | --- | --- |
| Shipbubble | Preparation used a test-specific route/screen and sandbox-only configuration. | Neutral configuration, routes and screen are implemented, with persisted environment and conditional test notice. Selected-quote booking and known-reference recovery are now implemented; see docs/commerce/shipbubble-booking.md. Signed tracking and catch-up now use the same environment-selected flow. Checkout/order linkage and frozen packing are implemented; full/partial sandbox booking/recovery passed. Provider-sent callbacks still lack the required signature. Actual live route, funding and carrier cancellation/return/handover acceptance remain pending; corrected receipt authority is recorded in the issue 6 completion report. |
| Payluk | Runtime previously rejected live keys and hardcoded test identity. | Shared configuration now propagates mode through onboarding, profiles, checkout, webhooks, verification, wallets, polling and commission evidence. The normal customer screen supports both modes; old routes are aliases. Legacy encrypted records retain their byte-compatible test contexts. Independent settlement safety reads use the bound payment environment without requiring current credentials. Provider contract and lifecycle acceptance remain pending. |

Payluk's environment correction uses the same integration in both modes. The
[26 November confirmation record](../commerce/payluk-meeting-confirmations-2026-11-26.md)
now settles the owner-reported capabilities. Supported release/payout adapters
exist; new request/notice, item isolation, waiver and refund funding work belongs
to MartsPlaza. Do not retain a blanket provider-reply blocker for those answers. Removing a production guard alone would be unsafe and
would not satisfy this requirement.

References: [Payluk authentication](https://docs.payluk.ng/authentication)
documents key-selected environments and customer scoping;
[fixed Payluk checklist](../commerce/payluk-completion-checklist.md) retains
the agreed five items. This correction stays within those items; it does not
create a replacement completion list or mark any provider acceptance complete.

Current operational settings and remaining capability gates: [Payluk runtime configuration](../commerce/payluk-runtime-configuration.md).
