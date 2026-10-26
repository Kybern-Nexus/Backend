# Merchant launch benefits

The owner-approved introductory waiver is zero MartsPlaza commission for 30
elapsed days from the first time a verified merchant opens their store for orders
with a published product. Provider charges remain separate. Commission will be
locked at authoritative payment confirmation when that workflow is implemented;
this slice does not enable payments or billing.

## Trusted waitlist source

Only an operator with database access can ingest source records. There is no
merchant, buyer or public endpoint for adding eligibility. The import requires
email, original aware join timestamp and a durable source reference:

```json
[{"email":"merchant@example.com","joined_at":"2026-10-01T12:00:00+01:00","source_ref":"waitlist-export:row-1"}]
```

Use a private local file, never commit it. With the configured local database
migrated, validate without committing:

```sh
.venv/bin/python scripts/import_merchant_waitlist.py /private/path/waitlist.json
```

Commit after checking the trusted source:

```sh
.venv/bin/python scripts/import_merchant_waitlist.py /private/path/waitlist.json --apply
```

The import is atomic, bounded and idempotent for identical provenance. Conflicting
source facts or future/naive timestamps are rejected. Output contains counts,
not submitted emails. Database credentials remain the operator boundary; this
script is not exposed to merchant credentials or included as a public HTTP action.
No real waitlist records have been imported by implementation/testing.

## Activation and status

Catalog publication and store availability mutations record activation inside
their existing transaction, after checking account/store eligibility and a
published product. Merchant identity is the unique activation key: another
product, pause/reopen or replacement store does not restart the clock. A trusted
matching waitlist record is claimed once; consumed email benefits cannot become
claimable again merely because an account is deleted. Join provenance remains
separate from user deletion. Confirm retention obligations before real ingestion.

`GET /api/v1/commerce/merchant-benefits` is cookie-authenticated, private/no-store
and returns only the current merchant's rate, status and dates. No account IDs,
email digests, imported source references or other merchants' eligibility appear.
It performs no activation/claim writes. The merchant dashboard consumes it with
an account-specific cache key, explicit loading/error states and Nigeria-time
expiry display. Catalog public DTOs remain unchanged.

Migration `c01d20261026d` follows `e01c20261025c`. Existing store owners receive
an explicit unknown-history marker, never a guessed activation date. Late imports
for already activated merchants require operator review, rather than silently
starting a new waiver. Both situations have truthful dashboard states. This
slice does not add a history-reconciliation UI or assume access to the actual
waitlist. Downgrade refuses to discard any recorded source/activation history.

## Deferred provider work

At the user's request, Payluk and GIGL verification/activation is deferred while
local engineering proceeds. No provider account, funds, credentials or messages
are used here. Next local commerce work is authoritative financial/order snapshots
and payment-time commission locking; actual fee/settlement, stock/payment races,
refund execution and carrier serviceability retain their owning dependencies.
