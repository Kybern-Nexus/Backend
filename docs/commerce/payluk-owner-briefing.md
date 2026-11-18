# Payluk integration: owner briefing

Status: 2026-11-17. MartsPlaza is a product of **Kybern Nexus Limited**.

**Checkout activation is resolved.** A ₦1,000 simulated Test Bank collection
succeeded and an independent merchant API read confirmed `OPENED / ONGOING`.
No real money moved. See the [updated evidence and historical blocker](payluk-checkout-activation-blocker.md).
The owner has now confirmed actual signed escrow-created intake and canonical
worker verification on the local backend. Durable application binding, capture verification and gated payment/stock/ledger
application are now implemented and tested with synthetic provider replies.
Financial-policy/provider acceptance and buyer checkout remain incomplete;
MartsPlaza buyer payments are not enabled.

An audited staging maintenance re-verification command is now available. It
preserves old evidence and cannot reopen settled/refund-required funding or mark
a payment paid. See [the procedure and remaining limits](payluk-reverification.md).
Assigned MFA settlement review is now implemented through the existing support
work queue; see [the operator procedure](payluk-settlement-review.md). Actual
provider refund/reversal, release and withdrawal integration remains pending.

Indexed settlement safety checks now avoid scanning unrelated account history.
After upgrading, run the [historical projection procedure](payluk-settlement-safety.md)
until all test-account verification history is projected. This does not execute
refunds or establish bank refund completion.

See the [remaining integration checklist](payluk-completion-checklist.md) after
each implementation push. Missing funding notifications can now be recovered
from existing bindings using [bounded canonical polling](payluk-funding-discovery.md);
[Escrow settlement monitoring](payluk-settlement-polling.md) is now available as
an explicit opt-in. It now checks both seller escrow status and the original buyer payment for
reversals; combined item 1 validation is recorded in the completion checklist.

## What is working

- The supplied test secret successfully reads the Payluk merchant balance and
  merchant customer list.
- A synthetic buyer and seller were created in staging, retrieved and checked
  against their profiles. Repeated runs reuse the same records without creating
  duplicates. This does not mean real MartsPlaza accounts have been uploaded.
- The backend has PostgreSQL customer ownership, consent provenance, encrypted
  profile snapshots, a durable create fence and reconciliation states. It checks
  the authenticated actor, verified email, active account, profile and provider
  permissions. A changed profile goes to review. The public consent/onboarding
  UI has not been connected.
- A staging callback endpoint authenticates the raw-body HMAC-SHA512 signature,
  checks merchant/environment, encrypts and commits the notification before
  returning 202. Duplicate deliveries are recorded once; conflicting data goes
  to review. Unknown events are retained as ignored.
- All staging integration gates default to off. The staging route cannot
  be enabled in production. Buyer checkout, provider release, refunds and withdrawals remain disabled.
  Internal staging capture application has a separate explicit default-off gate.

The owner reported **verified signed callback intake and canonical worker
verification** on the local backend after registering the temporary tunnel URL.
See [capture/binding progress](payluk-capture-binding.md). Cloud-side callback tests
use synthetic signed requests against the real application and PostgreSQL. The publishable key has now been exercised through the official
SDK/session endpoint. After activation, session creation and a simulated test
payment succeeded. No real funds movement has occurred.
Application mapping tests use simulated provider responses; the real Payluk
customer fixtures remain separate from application users.

The read-only reconciliation worker, leases/recovery, shared read budget,
canonical snapshots, monitoring/dashboard/alerts and SDK session transport are
now implemented. They do not constitute an accepted payment/release adapter.

The real ₦1,000 escrow probe returned ₦15 total fee. That is a quote, not proof
of a provider-only rate or commission split. The 2% illustration below remains
an illustration from the docs, not our account's confirmed fee schedule.

## What Payluk does in the intended design

1. MartsPlaza creates the buyer/seller as customers under its Payluk merchant
   account, after appropriate profile-sharing consent.
   Buyers will need a mobile number at this stage; lightweight email/social
   registration alone does not currently provide a complete Payluk profile.
2. A backend-owned order/quote creates the accepted escrow structure.
3. Payluk Checkout collects buyer payment into partner custody, using a temporary
   virtual account. Staging testing uses the Payluk Test Bank.
4. An authenticated notification triggers canonical server-side verification.
   Only that verified result can enter our existing payment/stock/ledger flow.
5. Receipt, disputes, refunds and releases follow the agreed platform rules once
   Payluk's contract has been confirmed to support them.

We are **not** adding another direct Paystack checkout to this flow. Payluk may
use payment rails internally; the API docs do not guarantee which processor.
`pay-escrow-buy` spends an existing buyer wallet balance and is not a substitute
for collecting a new buyer payment. A browser SDK success callback, wallet
balance change or signed webhook alone is not authoritative payment proof.

## Commercial rules that stay in place

- MartsPlaza commission is 5% of each item's agreed negotiated price **before a
  merchant promotion**, excluding delivery.
- Eligible waitlist merchants have zero MartsPlaza commission for 30 days from
  first qualifying store activation. Provider charges are not automatically
  waived. Payment-time snapshots lock the agreed commission.
- Protected refunds reverse commission proportionally. Voluntary refunds retain only already-collected commission and actual non-refundable processing fees after exact buyer confirmation.
- Sellers bear original fees on sales and protected refunds; disclosed voluntary refunds retain them from the buyer. Owner approval on 2026-11-17
  makes buyers responsible for the dynamically quoted bank withdrawal fee on
  refunds, with exact bank net displayed and explicit confirmation required.
  Original escrow fees cannot be silently passed to the buyer.

**Do not set a global 5% Payluk commission and assume this implements our policy.**
Payluk describes an account-level rate, while our waiver differs per merchant and
our commission base can differ from the discounted escrow amount. For example,
a ₦9,000 negotiated price with a ₦1,000 promotion still earns ₦270 commission,
not ₦240. We need an accepted way to represent that exactly.

## Illustrative money breakdown, not an accepted provider quote

Suppose merchandise is ₦10,000, there is no promotion/waiver, the courier quote is
₦1,000, and the only provider charge is the documented 2% of merchandise:

| Allocation | Amount |
| --- | ---: |
| Buyer pays | ₦11,000 |
| MartsPlaza 5% commission | ₦500 |
| Illustrative Payluk 2% charge | ₦200 |
| Seller receives before any other confirmed charges | ₦9,300 |
| Delivery allocation | ₦1,000 |

This is **not** the final settlement amount: collection, withdrawal, VAT,
non-refundable fees, caps and any additional partner charges need confirmation.
Always use the provider's returned quote and agreed fee contract. Delivery is
not MartsPlaza commission. Payluk's documentation credits delivery to the merchant
wallet at escrow completion; it does not prove automatic payment to GIGL, or how
we fund a delivery booking before receipt. That working-capital/settlement path
still needs a decision and provider confirmation.
Payluk's API expresses amounts in naira, including decimal kobo; our ledger uses
integer kobo. The financial adapter must make that conversion exactly and must
not assume a gateway's minor-unit convention applies to Payluk.

## Questions Payluk needs to answer

| Area | Our requirement / question |
| --- | --- |
| Receipt and seller claims | Can seller claims be disabled or controlled so release follows verified delivery/pickup and our three-day dispute window? Docs currently describe claims one day after a delivery window. |
| Independent items | Can one item be held/disputed/refunded while unrelated items in the same store order release normally? Include partial quantities and split outcomes. |
| Minimum amount | Standard escrows currently document a ₦1,000 minimum. How do we support cheaper items and small custom food quantities without compromising item-level protection? |
| Commission | Can each escrow represent our exact pre-promotion commission and individual merchant waiver, rather than only a global rate? |
| Commission reversals | Can our merchant commission reverse proportionally on partial/full refunds? Docs say split resolutions retain the escrow fee and charge commission once. Separate our reversible commission from non-refundable provider charges. |
| Delivery | Additional fees are standard-escrow-only and settle at completion. How are per-item delivery refunds and courier payment before receipt supported? What applies to milestones? |
| Bank refunds | Docs describe buyer-wallet refunds. Can refunds reach the buyer's bank account, with what KYC, minimums, fees and completion evidence? |
| Merchant KYC and withdrawals | What must each seller submit? Can KYC be completed without forcing our buyers to undergo seller-level onboarding? Confirm withdrawal minimums, partial withdrawals and verified bank ownership. |
| All fees | Provide the business fee schedule for collection, escrow, settlement, withdrawal, disputes, refunds and VAT, including who pays each and whether it is refundable. |
| Custody and operating roles | Confirm the contracting/custody entity, safeguarding, marketplace responsibilities and what MartsPlaza may control. A provider wallet alone does not settle our regulatory responsibilities. |
| Reliability | Confirm create idempotency, lookup/reference guarantees, webhook replay, event identity, rate limits and statement export. Docs differ between 10 and 60 requests/minute. |

These are open compatibility questions, not evidence that every capability is
impossible. We will evaluate supported alternatives with you before changing a
product requirement. No fallback financial behavior is silently enabled.

## What you need to obtain or configure

1. Signed test discovery identified merchant scope, and the owner configured it
   in the local API/worker/dispatcher. Do not substitute the wallet/customer ID.
2. The owner registered a temporary HTTPS test callback and confirmed signed intake
   and canonical verification. Keep that tunnel running for further test events;
   use a stable managed endpoint for release. Preserve raw body/signature headers.
3. Payluk's dashboard screenshot labels its webhook history as **live-mode** only;
   local intake provides the test-delivery evidence. Keep test/live endpoints and
   secrets separate; do not switch to real money to populate the dashboard logs.
4. Test Bank collection passed with synthetic accounts and simulated funds; do not
   submit real BVNs or bank credentials to repeat those tests.
5. Obtain written answers to the compatibility/fee questions above while we finish
   durable application binding, approved consent/checkout UI and recovery.

Never place the secret key, encryption key ring or profile-binding key in
frontend variables, screenshots, Git or browser requests. The publishable key is
intended for the SDK, but has not yet been wired into our browser checkout.

## Application settings

Compose uses `MP_` prefixes in ignored `.env.compose`; direct Python execution
uses the unprefixed names below. The fixture CLI reads unprefixed test keys from
the separate ignored `payluk.staging.env`. These files are not interchangeable
automatically. Copy private values locally into the correct configuration.

| Setting | Purpose |
| --- | --- |
| `PAYLUK_API_BASE_URL` | Staging origin, `https://staging.api.payluk.ng` |
| `PAYLUK_CHECKOUT_BASE_URL` | Separate publishable-key checkout host, `https://staging.live.payluk.ng` |
| `PAYLUK_SECRET_KEY`, `PAYLUK_PUBLIC_KEY` | The supplied test credentials |
| `PAYLUK_MERCHANT_ID` | Confirmed numeric account scope |
| `PAYLUK_PROFILE_BINDING_KEY` | Dedicated random secret, at least 32 characters; do not casually rotate existing profile fingerprints |
| `PAYLUK_ENCRYPTION_KEYS` | JSON map of key IDs to base64-encoded random 32-byte AES keys; keep old keys while encrypted records need them |
| `PAYLUK_ACTIVE_KEY_ID` | Key used for new encrypted profiles/notifications; defaults to `v1` |
| `PAYLUK_STAGING_ONBOARDING_ENABLED` | Enables the internal staging mapping service; defaults off and does not add a public consent UI |
| `PAYLUK_STAGING_WEBHOOK_ENABLED` | Enables durable staging notification intake; defaults off and does not enable payment execution |
| `PAYLUK_STAGING_RECONCILIATION_ENABLED` | Enables read-only canonical verification jobs/recovery; defaults off and does not enable financial execution |

The callback answers 202 only after commit, 401 for untrusted notifications, 413
for an oversized body, 415 for non-JSON content, and 503 when it cannot save the
notification. Disabled staging intake answers 404. Saved `pending` records can
enter the separately enabled canonical lookup worker; no financial consumer is
active. Conflicts use
`review`; unknown event names use `ignored`.
Back up the encryption key ring separately from the database and retain old
keys while their records are needed. Coordinate API-secret rotation with Payluk's
callback retry/replay behavior; API signing keys and storage-encryption keys
serve different purposes.

Apply the normal Alembic upgrade before enabling these features. The new revision
is now `c02e20261113b` after the intake foundation `c02d20261113a`. Populated
provenance blocks downgrade. Key
retention/rotation, personal-data retention, audited replay and
production operational acceptance still need completion before launch.

## What comes next

1. Complete durable backend order/attempt/customer/escrow mapping and budgeted
   evidence collection; callback verification already passed on the owner's backend.
2. Connect approved profile consent and eligible onboarding screens.
3. Choose the escrow-to-item structure after resolving the partner questions.
4. Exercise Checkout SDK + Test Bank, then exact payment/stock/ledger binding.
5. Validate release, disputes, partial refunds, delivery settlements, merchant
   KYC/withdrawals and statements end to end.
6. Perform a separate production configuration and release review. The current
   staging gate deliberately cannot be turned into production merely by swapping
   keys. GIGL onboarding/quotes and Akure delivery validation remain separate work.

The read-only connector and operational foundation are implemented. Browser
consent and accepted financial adapters still require engineering and validation;
payment execution remains gated by the partner contract and staging evidence.

## Official references

- [Developer portal](https://www.payluk.ng/developers)
- [Authentication and merchant permissions](https://docs.payluk.ng/authentication)
- [Checkout SDK](https://docs.payluk.ng/sdk/introduction)
- [Fees and settlement](https://docs.payluk.ng/concepts/fees-and-settlement)
- [Webhooks](https://docs.payluk.ng/concepts/webhooks)
- [Standard escrow creation](https://docs.payluk.ng/api-reference/escrow/create-escrow)
- [Payluk Test Bank](https://docs.payluk.ng/guides/payluk-test-bank)

Implementation details, private fixture commands and earlier staging evidence:
[Payluk staging runbook](payluk-staging.md).


## Refund destination change — 18 November 2026

The owner approved a provider-held buyer wallet as the refund destination, branded
in MartsPlaza and clearly disclosed. Withdrawal is separately requested and
confirmed, with a ₦1,000 bank-net minimum plus the buyer-paid fee. Bank details
are no longer a prerequisite to wallet refund credit. The staging wallet module
now separates verified credits/accounting from independently consented bank
withdrawals. See [implementation and limits](payluk-buyer-wallet.md).

The 18 November voluntary-refund amendment resolves the original fee for newly
disclosed voluntary cases: ₦9,800 is the entitlement on ₦10,000 when the retained
fee is ₦200 and commission is uncollected. Protected seller-fault or legacy
refunds still owe the original full entitlement and require verified funding for
any shortfall. The remaining provider contracts (partial and
released-escrow refunds, custody and finality) stay under item 4; actual
provider-backed lifecycle acceptance stays under item 5. None is marked complete.

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](../product/launch-commercial-policy.md) for the controlling rules.
