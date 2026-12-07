# Waitlist eligibility and commission waiver — 7 December 2026

## Current scope

The owner approved all 29 current waitlist entries (17 original sellers and 12
original buyers) to qualify if they become merchants and verify the same email.
Original interest is not identity verification. The existing policy remains one
30-day window from the first actual store activation (open for orders with a
published product). Closing/reopening does not restart it; each sale locks its
commission at confirmed payment. Provider/delivery charges remain separate.

Implemented: trusted volume-snapshot normalization, dry-run/apply import with
expected-count protection, audited late linking to an existing known activation,
private merchant benefit/expiry and rebate status, and durable pending rebate
liabilities for canonically collected waived commissions. Unknown activation
history and imported-after-payment exceptions require explicit review. No original
activation time or sealed paid sale is silently rewritten.

Not implemented: automatic transfer from the company commission wallet to merchant
customer wallets, or financial release based on a composite rebate plus escrow
credit. Pending rebates are never added to available proceeds. Do not treat this
work as provider-backed proof that an eligible seller received zero-commission cash.

## Deploy first

Use the validated new backend image and migration `c01w20261207`. The importer is
included in that image at `/app/scripts/import_merchant_waitlist.py`. Deploy the
updated frontend for the proceeds-page benefit card. Recreate workers with the
same image so commission polling recognizes `waiver_due`. Deploy the waitlist
storage/auth fixes separately using its existing EC2 volume; do not replace that
volume. Nothing in these instructions uploads private waitlist data to GitHub.

## Private EC2 snapshot

Run from `/opt/martsplaza-integration`. These commands copy the existing file;
they never stop or edit the source container. The destination directory is private.

```sh
install -d -m 700 var/private/waitlist
docker cp waitlist:/app/.data/waitlist.json var/private/waitlist/source-20261207.json
chmod 600 var/private/waitlist/source-20261207.json
```

Keep that snapshot as the pre-import backup. If validation reports a corrupt or
incomplete snapshot, retry the read into a new filename; never replace live data
with an empty list. The legacy v4 writer does not use atomic replacement. Do not
paste the snapshot or an admin export into chat, issue bodies or logs.

Copy the snapshot into the API container and restrict it to its application user:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml cp var/private/waitlist/source-20261207.json api:/tmp/martsplaza-waitlist-20261207.json
docker compose --env-file .env.integration -f compose.integration.yaml exec --user root -T api chown appuser:appuser /tmp/martsplaza-waitlist-20261207.json
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api chmod 600 /tmp/martsplaza-waitlist-20261207.json
```

## Validate and preview

```sh
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/import_merchant_waitlist.py /tmp/martsplaza-waitlist-20261207.json --format waitlist-volume --expected-count 29 --reconcile-known-activations
```

Default mode rolls back the entire transaction. Output contains only counts and
reconciliation statuses. Both buyer and seller records are included. The adapter
preserves original signup timestamps and stable source IDs, normalizes verified
email matching, and imports no names, phone numbers or store links. Invalid dates,
missing/invalid roles/IDs, future timestamps and duplicate emails stop the import
rather than discarding or rewriting provenance. No raw email appears in errors.

The expected count is a snapshot sanity check, not a product enrolment cutoff.
If legitimate new signups increased it, review the updated count instead of
dropping entries to force 29. Do not import an unreviewed alternative export.

After reviewing the preview, the same command with `--apply` commits it:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/import_merchant_waitlist.py /tmp/martsplaza-waitlist-20261207.json --format waitlist-volume --expected-count 29 --reconcile-known-activations --apply
```

Reimporting unchanged facts is idempotent. Conflicting provenance stops and rolls
back. A verified existing merchant is linked only when its known activation is
on/after the original waitlist signup and the benefit is not claimed by another
account. The original activation date remains fixed: a store activated eight days
ago has 22 days left, not a fresh 30. Unknown historical activation is left for
review, not guessed from store creation. Unverified accounts and people without
an activated store remain eligible candidates awaiting the normal requirements.

Remove the temporary container copy after successful import; keep the protected
backup according to the private-data retention policy:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api rm /tmp/martsplaza-waitlist-20261207.json
```

## Cash reconciliation boundary

A real commission charged on a sale whose sealed payment terms specify 0%
creates one immutable-source `waiver_due` observation and a pending rebate owed
to that merchant. Unique provider origin prevents duplicates. A later reversed,
failed or inconsistent commission record moves the rebate to review and retains
its provenance. Amounts are exact integer kobo; API totals are decimal strings.
Summaries are merchant/account/environment scoped, and key rotation does not mix
test and live balances. A pending rebate is not a bank payout or cash credit.

The former branch attempted to record a waiver without a required collection FK,
which fails the real database constraint; the new explicit state and liability
resolve that defect. This is accounting/provenance, not a fictitious transfer.

## Exact Payluk clarification required

The current create-intent documentation requires a customer-id sender. MartsPlaza
commission is received in the merchant/company wallet; that wallet is distinct
from merchant customers' wallets. We must not use an unrelated customer's funds
or invent an undocumented company endpoint. No financial API write was made here.

Prepared question (not sent):

> Our commission arrives in our own merchant/company wallet. We need to return
> it to an eligible merchant customer's Payluk wallet. Which supported endpoint,
> authentication/header and sender identity can debit the company wallet? If it
> uses a company-owned customer wallet instead, how is commission credited or
> transferred there with auditable source/recipient records? Please supply the
> intent/execution and canonical debit/recipient-credit example, fee responsibility,
> minimum amount and idempotency/recovery contract. Our meeting confirmed transfers
> between wallets support any amount; please confirm that for this company route.

Provider docs rechecked 7 December:
- https://docs.payluk.ng/api-reference/payments/create-payment-intent.md
- https://docs.payluk.ng/api-reference/payments/verify-payment.md
- https://docs.payluk.ng/api-reference/merchant-account/overview.md

Once that contract is confirmed, complete company-funded execution, verified debit
AND merchant credit, composite release reconciliation, failed/reversed transfer
handling, small-amount support and provider sandbox acceptance. Do not mark the
waitlist financial promise complete before the merchant actually receives it.
