# Payluk staging integration

Current blocker: checkout returns **HTTP 400, `Merchant account is not active`**.
See [activation evidence and support message](payluk-checkout-activation-blocker.md).
Secret-key APIs work; full payment integration is not complete or enabled.

2026-11-13: the owner supplied test keys and reopened provider integration.
The keys are stored only in the ignored `payluk.staging.env`, mode 0600.
No credentials belong in this document, examples, commits or test fixtures.

Run from Backend using the existing Python environment:

```sh
venv/bin/python scripts/check_payluk_staging.py --env-file payluk.staging.env
```

Use `.venv/bin/python` if your local virtual environment is named `.venv`.
For another machine, create a private file containing `PAYLUK_API_BASE_URL`,
`PAYLUK_SECRET_KEY` and `PAYLUK_PUBLIC_KEY`, then `chmod 600` that file.
The staging origin is `https://staging.api.payluk.ng`. The tool also accepts
these variables from its process environment when `--env-file` is omitted.

The check performs only merchant-wide GETs to `/v1/merchant/balance` and
`/v1/customers?page=1&limit=1`, without a customer-id header. It emits allowlisted
status metadata, never balances, profiles, provider errors or response bodies.
It refuses production origins/live keys and does not follow redirects or retry.
It is not connected to browser checkout or financial execution.

## Observed access

Both endpoints returned HTTP 200 and a JSON envelope with numeric status 200
using the supplied staging secret. This establishes read access to these
merchant super-admin endpoints only. The publishable key now reaches the SDK
session endpoint but is rejected as `merchant_inactive`. No customer, escrow, payment, refund or withdrawal
was created by these read-only checks. Subsequent customer fixture verification
creates two synthetic customer records, as described below.

## Customer onboarding verification

The staging adapter now creates, looks up and verifies a customer against the
expected name, normalized email and Nigerian phone. It sends no BVN, follows no
redirects, makes no automatic retries and does not expose provider profiles or
response bodies in diagnostics. Ambiguous profiles, permissions, identifiers or
pagination fail closed.

```sh
venv/bin/python scripts/verify_payluk_customers.py --env-file payluk.staging.env --create-fixtures
venv/bin/python scripts/verify_payluk_customers.py --env-file payluk.staging.env
```

Both commands passed against staging on 2026-11-13: a synthetic buyer and seller
were created, retrieved by ID and matched to their expected profiles. The second
command reused their saved mappings and performed no creates. The fixtures use
`example.invalid` email addresses; no real buyer/seller details are uploaded.

The private SQLite file at `var/private/payluk/customer-fixtures.db` is only a
lab fixture journal, excluded with its SQLite sidecars by `/var/private/payluk/`
and stored with mode 0600.
Private env files and the fixture directory are also excluded from Docker build
contexts; the runtime image copies application code rather than lab state.
It is **not** application identity storage. A committed `submitting` fence
precedes each POST. Restarted or concurrent runs may look up an uncertain create,
but never repeat it automatically. An absent lookup after uncertainty does not
prove a create failed. Keep this journal between runs; do not delete it to retry
an uncertain operation. Inspect/resolve with the provider before any reset.
The CLI binds the journal to a digest of its staging origin and secret, refusing
reuse with a different key. Key rotation needs a reviewed journal migration;
deleting the journal is not a reconciliation strategy.
Application mappings now use PostgreSQL as described below. The lab journal
is not imported into application users. Browser consent and lifecycle integration
remain pending before browser use.

Observed response difference: a missing email lookup returns HTTP 400 with
`status: false` and exactly `No customer found with the provided email`, rather
than the empty page implied by the reference. Only this exact combination on
email lookup is treated as absence. Other errors remain uncertain.

## Webhook authentication foundation

`api/infrastructure/payluk_webhooks.py` verifies HMAC-SHA512 over bounded raw
bytes using constant-time comparison, then requires the expected merchant and
`test` environment. Duplicate JSON keys, non-standard numbers and malformed
envelopes are rejected. Private payloads are excluded from object representations.
Unknown signed events can be routed for safe handling without implying success.
The verifier is now used by the default-disabled staging callback route below.
The owner confirmed actual signed escrow-created intake and canonical worker
verification on the local backend (E-C02-008). Application commerce binding remains
incomplete; no browser callback or signature alone may confirm payment.

## PostgreSQL-backed staging integration

Migration `c02d20261113a` adds private `payluk_customer_bindings` and
`payluk_webhook_intake` tables. The internal mapping service in
`api/infrastructure/payluk_persistence.py` requires an active verified-email user,
matching authenticated actor, a valid profile, explicit consent version and
enabled staging configuration. It encrypts the consented profile with a dedicated
rotating AES key ring and commits a unique account/user claim before provider I/O.
Repeated/concurrent or uncertain creates use lookup rather than another POST.
Profile/role changes, insufficient permissions or cross-user customer collisions
require review. The profile fingerprint is keyed and account/user-bound.

The service has real PostgreSQL integration evidence with simulated provider
responses. It has not uploaded real application users or connected a consent UI.
Verified email/profile matching does not imply phone verification or completed KYC.

`POST /api/v1/integrations/payluk/staging/webhook` is excluded from browser API
documentation and disabled by default. Enable only after merchant scope and
private keys are configured. It accepts one signature header and bounded JSON,
authenticates before DB access, then saves encrypted bytes before returning 202.
Duplicates are serialized across processes and counted; envelope timestamp/JSON
format changes do not create new work. Conflicting data for a provider event is
retained in review. Reversals are separate events. Unknown event names are saved
as ignored. Invalid notifications return 401; storage/commit failure returns 503.
Neither intake nor acknowledgement changes money, orders, stock or the ledger.

Intake now connects to separately enabled read-only canonical verification.
It is not a financial consumer. Accepted order/quote/funds binding, retention and
operational acceptance remain required before payments. Fresh migration,
empty rollback/re-upgrade and populated rollback refusal have been tested in a
disposable database. Only the isolated verification database was upgraded here;
the running development stack was not rebuilt or migrated.

For setup, fees, owner actions and provider questions, see
[the owner briefing](payluk-owner-briefing.md).

## Canonical verification and SDK session transport

Migration `c02e20261113b` adds leased verification and per-account API budgets.
When enabled, intake, verification and the ID-only `payluk.verify` outbox event
commit together. Worker reads run after consumer commit. The dispatcher backfills
pending intake and recovers a lost post-consumption phase through persisted
deadlines. Leases reject stale workers; exhausted reads and mismatches need review.

Canonical reads use GET escrow/token or filtered transaction history, never the
mutating payment-intent verification endpoint. Decimal parsing preserves exact
naira/kobo conversion. Out-of-order events may resolve to a newer canonical state.
That encrypted snapshot is evidence only, not a quote or financial observation.

Reconciliation reserves one API slot per six seconds and one active lease per
account by default. Retry-after/backoff and bounded attempts survive restarts.
This budget covers worker reads, not manual lab probes or pending browser
onboarding. Checkout session transport uses only the publishable key, a distinct
host/client and an allowlisted return origin; secret-key headers are never reused.
Actual checkout remains blocked by partner activation.

The current official widget requires brand/callback functions at runtime even
where SDK types call them optional. Browser callbacks must only prompt an
authoritative order refresh, never confirm payment.

## Operations and recovery

- Keep all flags off until scope/private keys are configured. The new
  `PAYLUK_STAGING_RECONCILIATION_ENABLED` switch is separate from intake.
  Compose shares server configuration with API, worker and dispatcher; frontend
  and image build arguments receive no provider secret.
- Apply migrations through `c02i20261114d` before enabling features. Production
  is rejected by this staging implementation.
- Verification `queued`, `running` and `retry` states are recoverable reads.
  `verified` means a canonical record was checked, not that an order was paid.
  `review`/`dead` need investigation; do not reset audits/leases with unaudited SQL.
  Generic job replay does not clear a domain review gate.
- Keep required old encryption keys. Retention and audited domain recheck need
  acceptance before production; encrypted evidence is not silently pruned.
- Grafana's Payluk staging dashboard exposes finite-label counts/ages and
  collection freshness. Alerts cover collection failure/staleness, review/dead/unknown/rejected
  work, delayed reads and stuck session submissions. Disabled integration does not cause absent-data alerts.
- Server settings: `PAYLUK_VERIFICATION_MAX_ATTEMPTS` (6),
  `PAYLUK_VERIFICATION_TIMEOUT_SECONDS` (20),
  `PAYLUK_VERIFICATION_LEASE_SECONDS` (60),
  `PAYLUK_API_MIN_INTERVAL_SECONDS` (6 minimum). Confirm quota before raising load.

## Requirements needing provider confirmation

Current official documentation (reviewed 2026-11-13) describes these differences:

| Area | Payluk documentation | Required confirmation |
| --- | --- | --- |
| Claim timer | Seller claims one day after the delivery window | Can claims be disabled or gated by verified receipt plus our three-day dispute window? |
| Commission base | Account-level merchant commission added to Payluk's 2% escrow fee | Can each sale preserve 5% of the pre-promotion negotiated amount and the merchant-specific 30-day waiver? Use returned fee quotes, not a hardcoded fee estimate. |
| Refunded commission | Split resolutions retain the full escrow fee and charge commission once | Can merchant commission be reversed proportionally while the seller bears non-refundable provider fees? |
| Item isolation | Standard release closes an escrow; milestones release full milestone amounts | Verify independent item holds, partial quantities, disputes and settlement without affecting other items. |
| Minimum amount | Standard escrow creation requires at least ₦1,000 | Verify handling of lower-priced items and custom food quantities before choosing an escrow per item. |
| Delivery | Additional fee works only on standard escrows and settles at escrow completion | Verify proportional item delivery refunds and how delivery is paid before receipt without MartsPlaza holding funds. |
| Refund destination | Dispute refunds go to the buyer wallet | Verify bank refunds/withdrawal eligibility, minimums and charges against the agreed buyer experience. |

No requirement is relaxed. A standard escrow per item, milestones or separate
delivery collection are candidate designs, not approved implementations. Evaluate
their fee, checkout and reconciliation behavior before selecting one. Do not
configure a global 5% merchant rate and assume it implements the waiver or
pre-promotion commission base. Do not change account fee settings during discovery.

## Implementation sequence

1. Synthetic customer onboarding and the internal PostgreSQL mapping/fence are
   implemented; connect approved profile consent and lifecycle screens next.
2. Confirm escrow structure against item-level release/hold/refund requirements.
   A milestone is not automatically equivalent to a partially refundable item.
3. Verify fees and commissions: MartsPlaza takes 5% of the negotiated merchandise
   price before promotion, excludes delivery, supports the waitlist waiver, and
   reverses commission proportionally. Merchant earnings and delivery settlement
   must reconcile without collecting the same money twice.
4. Create staging escrows and launch SDK checkout with a server-bound reference;
   use Payluk Test Bank to simulate collection. Wallet-funded `pay-escrow-buy`
   is not an incoming-payment substitute. Never accept a browser callback alone
   as proof of payment.
5. Authentication and encrypted durable intake/deduplication are implemented.
   Continue canonical lookup, normalization, worker reconciliation and atomic
   payment/stock coordination through the existing commerce contracts.
6. Exercise receipt-based release, disputes, partial refunds, bank withdrawals,
   fees, duplicate events, timeouts and recovery before enabling execution.

Existing provider-independent commerce calculations and orchestration remain
authoritative. Successful read probes do not close DEC-01 or launch acceptance.
Historical documents calling activation deferred describe the earlier phase;
staging discovery is now underway, while transactional acceptance remains open.

## Official sources

- [Authentication and merchant roles](https://docs.payluk.ng/authentication)
- [Merchant customer onboarding](https://docs.payluk.ng/api-reference/merchant-customers/overview)
- [Merchant balances and earnings](https://docs.payluk.ng/api-reference/merchant-account/overview)
- [Checkout SDK](https://docs.payluk.ng/sdk/javascript)
- [Test Bank](https://docs.payluk.ng/guides/payluk-test-bank)

The current merchant-account docs describe separate merchant commission and
delivery earnings. This is promising, but is documentation evidence rather than
proof that our exact fee base, waiver and reversal rules work. Staging tests and
provider clarification must resolve differences before execution is enabled.

## Checkout session submission records

Internal durable session dispatch/recovery is implemented with encrypted opaque
sessions and a committed one-POST fence. The sweeper quarantines stale claims as
unknown, never resubmitting them. See [session dispatch scope and operations](payluk-session-dispatch.md).
This is not an enabled browser checkout or payment/stock/ledger bridge.

## Escrow create submission records

E-C02-011 adds committed create claims, encrypted responses, separately budgeted
canonical binding and a shared account budget for SDK session initiation. See
[escrow creation and remaining gates](payluk-escrow-dispatch.md). Creation recovery
never repeats an uncertain POST; canonical GET recovery is bounded and safe to
resume. New checkout labels use product/store names. These internal functions do
not enable application payments or replace the pending capture/coordinator bridge.

## Durable capture verification gate

E-C02-012 adds two budgeted capture read phases and retained encrypted evidence,
with atomic job/checkpoint transitions and read-only recovery. The separate
`PAYLUK_STAGING_CAPTURE_ENABLED` gate defaults to false. Evidence is not an order
payment, stock allocation or ledger entry. See
[capture checkpoints and remaining acceptance](payluk-capture-checkpoints.md).

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](../product/launch-commercial-policy.md) for the controlling rules.
