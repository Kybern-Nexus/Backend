# Merchant bank setup and launch payout policy

This implements the approved merchant-verification journey through account-name
resolution and explicit ownership confirmation. It does not approve a bank,
complete identity KYC or execute a withdrawal. Current resolved and confirmed
bank evidence can attest the approved bank-only launch payout eligibility.

## Configuration

The compatibility-named `PAYLUK_STAGING_SELLER_BANK_ENABLED` setting enables the
shared runtime; Compose reads `MP_PAYLUK_STAGING_SELLER_BANK_ENABLED`. Configure
matching test/live endpoints and keys, the merchant, encryption keyring and
profile HMAC key. Profile enrollment also requires onboarding to be enabled.
See [shared runtime configuration](payluk-runtime-configuration.md). These
settings do not define a separate test-only implementation. Bank checks expire after
`PAYLUK_SELLER_BANK_TTL_SECONDS` (default 86400 seconds).

## Merchant flow

The existing merchant verification page uses its authenticated eligibility API.
A merchant without a matching Payluk customer profile first consents to sharing
account name, email and phone for profile setup. A missing social-login phone can
be entered here; this does not verify phone ownership or establish KYC. Existing
conflicting profiles remain under review rather than silently adopting another
customer.

The merchant selects a bank, enters the ten-digit account number and acknowledges
the bank-data notice. Payluk resolves the account name using the merchant's own
customer context. The merchant then separately confirms ownership or business
authority over the displayed name, bank and masked digits. The screen shows bank confirmation separately from identity and business
verification. A current confirmed bank can satisfy launch payout eligibility;
financial and account holds can still pause withdrawals. Changing bank details requires a
fresh check; it never changes an existing withdrawal beneficiary.

Authenticated endpoints under `/api/v1/commerce/payouts/setup`:

- `GET /banks`: bounded cached public bank directory.
- `POST /profile`: explicit acknowledgement, client nonce, current profile notice
  version and optional missing phone.
- `POST /resolve`: client nonce, current bank notice version, sharing consent,
  bank code, account number and individual/business ownership type.
- `POST /{bank_id}/confirm`: separate explicit ownership acknowledgement.

Writes require CSRF and sign-in within fifteen minutes. IDs stay internal.
Provider calls happen outside database transactions. Shared provider budgets,
leases and exact nonce/body matching protect retries. An uncertain name enquiry
can retry the same request; changed details require a new check. No financial
instruction is submitted by these endpoints.

## Storage and verification limits

Account details and resolved names are encrypted with context-bound authenticated
encryption. Public responses expose bank name, resolved account name and last
four digits, never the full number. Immutable consent/audit records preserve the
notice and actor; confirmed or superseded evidence cannot be rewritten.
Cross-store reads and confirmations are forbidden. Expired, superseded or
profile-mismatched checks cannot establish the current confirmed bank.

`bank_verified` reflects a current resolved and confirmed bank. `kyc_approved`
and `identity_verified` remain false; `withdrawals_enabled` can be true under
`payluk_bank_resolution_v1` when there are no revocation or financial-review
holds. The legacy generic policy still requires identity and bank evidence for
other providers. Identity documents, BVN/NIN and CAC uploads are not collected by
this launch flow.

## Verification responsibility confirmed by owner

On 24 November 2026, the owner reported Payluk's meeting confirmation: Payluk
requires bank resolution only, does not require further KYC for these
merchant-customer transactions, and does not supply identity verification.
MartsPlaza owns any extra identity checks. The owner approved a launch without
blanket document-based verification and with business/CAC verification later.
See [the controlling launch policy](../product/merchant-verification-launch-policy.md).

This is owner-reported provider confirmation, not a claim that a written
provider agreement or every legal/operating requirement has been accepted.
Bank name resolution and merchant acknowledgement are not independent proof
of the human's identity. Existing historical facts are retained as audit
history, but old bank-derived `kyc_verified=true` facts do not authorize new
Payluk payouts. A fresh bank-only policy assessment is required.
