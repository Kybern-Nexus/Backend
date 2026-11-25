# Partner and production-account acceptance plan

Prepared for R-01 on 8 November 2026; current review 25 November. Payluk and
Shipbubble access/development deployments are available, with scoped evidence
and outstanding acceptance recorded in the current review register. Account creation does not establish API access, custody powers,
service coverage or contractual suitability. Local fixtures do not establish any
of these capabilities either.

Keep credentials in the private environment/secret store, never in this document,
issues, screenshots or chat. Record account/environment names and test references
without keys, full bank details, identity documents or customer information.

## What to prepare

| Service | Account/setup needed | Evidence needed before activation |
| --- | --- | --- |
| Payluk | Approved merchant/platform onboarding; API/sandbox access if offered; official integration documentation and technical contact | Confirm custody, item-level holds/releases, refund destination, partial refunds, withdrawal minimum/fees, bank-only launch verification, commission destination and authenticated event/reconciliation capabilities. Do not assume these are available merely from an account dashboard. |
| Shipbubble | Configured shared runtime, test account and scoped sandbox quote/booking evidence; live funding/route agreement still required | Verify intended Nigerian routes, exact quotes and prepaid wallet debit, cancellation/refund/return operations and physical handover. Simulator callbacks currently omit the required signature; a signed control succeeds. Nationwide configuration does not prove every route. |
| Email | SMTP account, verified sender/domain, SPF/DKIM/DMARC and approved sender address | Verification/reset/transactional delivery to controlled recipients, authentication/alignment, links/cookies at the deployed origin, bounce/failure behaviour and limits. Keep Mailpit for local development. |
| Web Push | HTTPS application origin and generated VAPID/encryption configuration | Consent, subscribe/revoke/logout, delivery after leaving the app on supported real devices, expired subscription handling and no private lock-screen content. iOS acceptance includes its supported installed-web-app conditions. |
| Marts model | Configured Gemini project/key, permitted model and billing/quota visibility | Grounded multilingual/market dialogue review, ambiguous acceptance, injection/privacy tests, token/usage accounting, rate limits, timeout fallback and enforced cost caps. Free quota does not substitute for a verified operating budget. |
| Storage/CDN and hosting | Intended application/API/media origins, private/public bucket policy and deployed TLS | Public optimized images, private dispute/bank evidence, cache HIT/expiry/purge, revoked media access, canonical store/product SEO and no authenticated-page caching. |

Paystack remains a possible payment gateway, not assumed escrow custody. Confirm
how Payluk accepts buyer funding and which processor it uses before adding a
second direct Paystack checkout or charging fees twice. The payment route is
still DEC-01 acceptance, not resolved by this checklist.

## Controlled acceptance sequence

1. Obtain current capability/contract/fee documentation; compare it with the
   agreed product rules. Record unsupported requirements explicitly. Do not
   silently relax item holds, refund scope or merchant withdrawal protections.
2. Configure credentials and webhook secrets in a dedicated integration
   environment. Keep live financial adapters disabled until their real contracts
   and fail-closed configuration have been reviewed. Whitelist only the intended
   authenticated endpoints; preserve TLS verification.
3. Run sandbox contract cases with synthetic merchants/buyers: valid, duplicate,
   reordered, forged, mismatched and missing events; provider timeout followed by
   lookup of the same reference; no blind second charge/refund/withdrawal.
4. Exercise one-store checkout, waitlist waiver and ordinary commission; verify
   fee/discount/delivery allocation per item. Check exact provider-reported money,
   not merely the success page.
5. Exercise exact-quantity receipt, dispute hold and unaffected-item release,
   seller-fault delivery-share refund, partial return/refund, policy-correct retained/reversed commission,
   cancellation before dispatch and reconciliation after uncertain outcomes.
6. Verify the approved current bank-resolution/confirmation gate (without claiming
   identity/CAC verification), concurrent withdrawals, actual fee consent, bank net
   receipt and available-versus-pending balances. Reconcile provider receipts with
   the application's immutable ledger and source identities.
7. Exercise intended nationwide Shipbubble routes with actual quote/booking/cancellation, store pickup handover, return
   evidence and missed deadlines, distinguishing expected dates from actual
   verified receipt. No carrier update alone may fabricate a buyer confirmation.
8. Perform controlled real-device email/push and real-model quality/cost checks.
   Record failures and manual accessibility/device findings alongside automated
   results, including keyboard, screen reader and theme behaviour.
9. Only after sandbox acceptance, agree a separately authorized capped real-fund
   pilot with named owners, amounts, recovery/refund plan and reconciliation.
   Preparing accounts or passing local tests does not authorize customer/live
   financial transactions or a production launch.

## Evidence record for each acceptance case

Record the exact Backend and Frontend commits, deployment/configuration version
(without secret values), provider/documentation version, environment and capability
scope, case ID, expected result, observed result, sanitized provider reference,
application audit/ledger references, timing, fees/amounts, tester and date. Mark
`passed`, `failed` or `blocked` explicitly; retain any difference between a provider
request being accepted and the final custody, refund or bank outcome.

Provider gaps remain attached to DEC-01/DEC-03; actual operations/security/SLO
owners remain DEC-07. Sender/device and deployed-web evidence remain DEC-10 and
DEC-11. Review findings before selecting integration work; do not infer new
partner APIs or weaken existing product rules from generic examples.
