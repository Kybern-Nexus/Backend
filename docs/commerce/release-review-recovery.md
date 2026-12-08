# Recovering a merchant payout blocked by release review

2026-12-08. Launch bank-only eligibility remains unchanged. BVN, NIN and business
verification are not additional steps for these merchants.

## Incident and evidence

Owner-provided EC2 diagnostics identified:

- Shea & Bloom Skincare & Beauty: confirmed bank; release is `needs_review`, most
  recent release reason `release_booking_blocked`. No local item release has been
  booked. Current coverage matches the frozen request; the financial review hold
  itself is the sole assessment blocker. The case's initial reason was lookup
  retry exhaustion; a later event escalated it for a binding mismatch.
- Kainos Gadgets: case marked `resolved` but still financially held. Its release
  is `needs_review`/`release_booking_blocked`. A native release is already booked;
  current coverage has changed and there is no additional quantity to release.

A bank change cannot fix either condition. Never toggle `financial_hold`, remove
history, credit a wallet directly, or resend delivery confirmation as a repair.
A case's original reason is not necessarily its latest escalation reason.

## Supported recovery

Deploy the updated Backend, Frontend and Admin builds. Run the normal migration
job (`venv/bin/alembic upgrade head`), through `a01v20261208` (including merge head `a01u20261208` and `a01t20261208`), before using the
new recovery endpoint. API and workers must run the same updated image.

In Admin → Finance & Payouts → Finance cases choose **Recheck release evidence**
for the named store's held release case. Enter an audit reason and confirm. The
endpoint requires a dedicated staff session, finance.operate, recent MFA, CSRF,
no staff conflict of interest, current case revision and an idempotent command.
A manual "close case" action still cannot waive financial holds.

The recheck calls Payluk's existing scoped **lookup only**, never submit,
confirm-delivery, a wallet transfer or a payout. Exact provider/reference/item,
quantity, amount, operation, frozen terms and chronology must agree. If that
operation is already booked for the same item/quantity/amount, it records the
existing cash and retires duplicate release work without another ledger credit.
Otherwise it books through the normal guarded release ledger with current receipt
and dispute coverage. Only this case's hold can be excluded during that atomic
assessment; other holds, commissions and refund obligations still apply.

A failed or inconclusive check retains the hold and existing balances. A cleared
release case does not promise payout eligibility if another independent blocker
remains. Refresh merchant payout status and review the actual payout fee before
requesting a withdrawal. No recovery action initiates that withdrawal.

### EC2 operator alternative

The new script is included in the runtime image. From `/opt/martsplaza-integration`:

```sh
# Listing only: no provider request and no changes.
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/reconcile_release_reviews.py --store 'Shea & Bloom Skincare & Beauty'

# Fresh provider lookup and evidence-gated atomic reconciliation.
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/reconcile_release_reviews.py --store 'Shea & Bloom Skincare & Beauty' --apply
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/reconcile_release_reviews.py --store 'Kainos Gadgets' --apply
```

The operator alternative requires trusted server-shell access. No key/bank details
are arguments or printed results. Exact store names must identify one store. The
CLI supports configured test/live keys and endpoints through the existing adapter.

`resolved` with `outcome: already_booked` means an existing matching credit was
recognized; `outcome: booked` means a missing local credit was recorded. In both
cases the hold and release intent are updated in the same transaction with
immutable reconciliation evidence. `review_required` means leave it held and
investigate the returned bounded reason, not request further KYC from the seller.

## Integrity and limitations

The migration adds immutable `commerce_release_reconciliations` linking the case
revision, retained provider response and actual native release. PostgreSQL checks
those economic bindings before allowing this narrow hold/state transition.
Unrelated payout/settlement holds remain non-waivable. Existing history is not
rewritten. A new escalation reopens a previously resolved case; it cannot remain
labelled resolved while new evidence puts it back under review.

The current recovery is for confirmed submitted Payluk **release** cases only.
It does not resolve disputed provider facts without a matching native cash
operation, authorize an unsupported refund, or clear account revocation. Provider
availability and current credential/profile scope are required. The two EC2
accounts still require an actual deployment and fresh provider-backed recheck;
local automated tests do not constitute that evidence.

## Upstream reconciliation (2026-12-08)

The owner's new `a04b20261208` revision is retained unchanged in migration
history. It branched from `a03b20261207` and allowed a staff annotation to clear
a financial hold without provider/ledger evidence. Merge head `a01u20261208`
joins it to the evidence-backed recovery chain and explicitly installs the final
guard, independent of parent migration ordering. Normal manual case resolution
continues to reject held cases; the new release recheck is the recovery action.
A dedicated test upgrades from exactly `a04b20261208` to `head`.

## Confirmed historical operation format

The owner's Kainos checks confirmed the exact old release-reference operation
and original-escrow event format. Migration `a01v20261208` permits this narrowly
bound historical booking to be linked to a fresh current cash-credit approval.
It preserves the old operation and ledger entry; no second credit is booked.
After deploying that backend revision, rerun only Kainos with `--apply`. A match
returns `resolved`, `outcome=already_booked`, `legacy_operation_linked=true`.
Different references, escrows and modern cash-credit operations remain held.
[Detailed evidence](../implementation/evidence/payluk-legacy-release-2026-12-08.md)
records validation and the pending actual EC2 recheck.

### Owner-confirmed result

The owner has completed the deployed recheck for both named stores: Shea & Bloom
returned `resolved/booked`; Kainos returned `resolved/already_booked` with
`legacy_operation_linked=true`. No repeated recovery command is needed for those
resolved cases. Refresh the merchant payout page, check eligibility and then
review a payout quote. Any later payout or bank-receipt test is separate evidence.
