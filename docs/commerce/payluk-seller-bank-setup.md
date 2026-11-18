# Merchant bank setup — staging

This implements the approved merchant-verification journey through account-name
resolution and explicit ownership confirmation. It does not approve a bank,
complete customer KYC, attest payout eligibility, or execute a withdrawal.

## Configuration

Default off: `PAYLUK_STAGING_SELLER_BANK_ENABLED=false`. Compose reads
`MP_PAYLUK_STAGING_SELLER_BANK_ENABLED`. Enabling requires staging reconciliation,
test credentials, the configured merchant, encryption keyring and profile HMAC
key. Profile enrollment additionally requires staging onboarding. Production
execution remains prohibited. Bank checks expire after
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
authority over the displayed name, bank and masked digits. The screen continues
to show identity and payout approval as pending. Changing bank details requires a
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

`bank_verified`, `kyc_approved`, and `withdrawals_enabled` remain false. No
eligibility attestation is created. Provider-approved KYC, payout capability,
commission routing, privacy/retention acceptance and the full provider lifecycle
remain separate launch gates. Documents, BVN and selfie collection are not added
before their provider and privacy contracts are accepted.

## Verification responsibility pending partner response

MartsPlaza owns the merchant-facing onboarding experience, platform admission and optional registered-business/CAC verification badge. Payluk must specify the evidence it requires before a merchant customer may withdraw. Whether Payluk supplies that identity/ownership flow directly, accepts MartsPlaza checks from an external provider, or requires a hosted flow remains unconfirmed. Name resolution and a merchant’s ownership acknowledgement do not independently prove bank ownership. No BVN/NIN fields or identity-provider integration are being added on assumptions. The owner has sent the clarification email; no partner response has been accepted.
