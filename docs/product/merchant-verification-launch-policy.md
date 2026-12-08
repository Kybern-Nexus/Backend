# Merchant verification launch policy

Approved by the product owner on 2026-11-24. Supersedes the original universal
merchant-KYC withdrawal gate in MER-02–04, PAY-07 and MP-15 of the current
product specification. Earlier specification versions remain historical.

## Provider clarification and launch decision

The owner reported Payluk's meeting confirmation: Payluk needs bank-account
resolution only, requires no additional merchant-customer KYC to process these
transactions, and does not provide that identity-verification service. Any
additional identity checking belongs to MartsPlaza. This records owner-reported
confirmation; it does not represent a signed provider contract or legal opinion.

MartsPlaza launches without mandatory BVN, NIN, selfies or identity documents for
every merchant. Business/CAC verification and its badge come after initial
launch. Bank confirmation grants neither an identity-verification badge nor a
verified-business badge.

## Basic merchant accountability

The payment profile contains the merchant's declared personal/legal name,
verified account email and provided contact phone. A provided phone number is
not labelled phone-ownership verified. An active account, current matching
provider profile and ownership of the store remain required.

Payluk resolves the bank/account number to its registered account name. The
merchant separately acknowledges authority to use the displayed individual or
business account. If the resolved name is wrong or unexplained, the merchant
must check the details or contact support before confirming. Trading names can
differ from personal bank-account names. This change introduces no automatic
name-rejection rule that would strand legitimate business-account users without
an approved review process.

Additional risk-based identity checks are a MartsPlaza responsibility. Existing
recent-sign-in protection for bank changes, encrypted bank details, audit trails,
revocation and financial review holds remain. This implementation does not add
an identity-document collection or adjudication service. Any later service
requires its own secure workflow, consent, data handling and evidence.

## Payout eligibility

The trusted policy `payluk_bank_resolution_v1` binds the store, current confirmed
bank, Payluk customer/account scope, assessment time and expiry. It records
`bank_verified=true` and **`kyc_verified=false`**. New Payluk payouts require this
policy, actual fee consent, eligible available proceeds and no effective
revocation/reconciliation hold. Identity documents and CAC are not launch gates.

The provider-neutral core still enforces identity/bank evidence under the legacy
`identity_and_bank_v1` policy for other providers. A browser cannot select or
attest either policy. Python and the PostgreSQL insert guard enforce the same
policy boundary.

Old bank-derived KYC assertions remain immutable historical evidence; they are
not reused as identity approval or as authority for a new Payluk payout. A fresh
bank-policy assessment may supersede them. A revoked eligibility fact is never
cleared by another status read or bank confirmation. Unknown financial outcomes,
refund obligations and account/financial holds remain independently effective.

## Financial review recovery (2026-12-08)

A financial hold must be presented as review, with a support contact and refresh
path, rather than an unfinished identity/bank-verification task. Confirmed banks
remain shown as confirmed. [Release review recovery](../commerce/release-review-recovery.md)
provides a fresh provider-read and ledger-backed reconciliation mechanism; staff
annotations alone still cannot waive a hold. It can recognize already-booked
cash or atomically book a missing supported release, retaining immutable proof.
