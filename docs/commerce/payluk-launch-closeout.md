# Payluk launch scope and acceptance

Updated 2 December 2026. This is the current launch summary; the fixed five-item
checklist retains its numbering. The owner approved deferring advanced refund
work until after launch. Earlier evidence and paid terms remain intact.

## Owner-verified sandbox journey

The owner reports testing the application end to end with Payluk test accounts:

1. Place an order and pay through Payluk.
2. Prepare/release the store-pickup order as the seller.
3. Verify the handover code and complete pickup.
4. Observe seller money move from processing to available.
5. Request a payout and receive a successful Payluk transaction result.
6. Confirm both the Payluk fee and MartsPlaza commission were deducted; this
   merchant had no waiver.

This is accepted as **user-verified sandbox evidence** for that journey. It does
not require repeating the same happy path before acknowledging progress. The
owner did not supply exact amounts, an order reference, deployed revision or a
company-wallet receipt, so none is invented. Sandbox success is not a live bank
receipt. The report establishes normal-sale fee deductions; it does not establish
waitlist cash waivers or a separate commission receipt observation.

## Basic refund scope

The launch implementation supports paid cancellation, explicit voluntary-fee
acknowledgment, canonical refund credit to the original buyer's Payluk-held wallet,
and separately requested bank withdrawal with a resolved bank account and exact
fee consent. A protected seller-fault refund preserves the full approved buyer
entitlement. Actual credited money and any outstanding seller-funded difference
remain separate. Quotes, processing states and support decisions never create
spendable cash. The minimum bank payout remains ₦1,000; wallet transfers have a
separate any-positive-amount contract.

Current automated evidence covers complete held-escrow refunds, cancellation and
dispatch races, duplicate operations, quote changes, failed/reversed payout gross
restoration, retained fees, bank eligibility and canonical release evidence.
Earlier dated provider refund/withdrawal journeys remain historical evidence;
the owner's report today does not claim a fresh refund exercise.

## Agreed post-launch refund work

These cases no longer extend the launch implementation queue:

- Funding shortfalls for cases requiring a physical return and review resolution.
- Conflicting competing original-fund sources and historical company-funded
  commission-reversal obligations.
- Additional automated recovery for exceptional post-release financial cases.

The implemented original-fee and approved no-return seller funding paths remain
available within their verified scope. Deferral does not waive a buyer's debt,
allow double payment, erase a historical promise, or permit staff to manufacture
provider settlement. Unsupported cases stay pending for support/reconciliation;
only verified cash becomes withdrawable. Financial holds are not bypassed.

## Remaining targeted launch acceptance

- **Basic refund:** exercise one current-deployment paid cancellation, confirm the
  disclosed deductions, observe canonical buyer wallet credit, then request a
  separately consented withdrawal. Do not mark this freshly provider-verified
  from today's purchase/payout report alone.
- **Waitlist benefit:** verify that an eligible merchant receives the actual
  promised 0% MartsPlaza commission cash effect. Local waiver accounting exists;
  the normal non-waived sale does not establish this benefit.
- **Seller-requested release:** the adopted Payluk notification/24-hour silence
  process is not covered by the buyer-confirmed pickup test. Its API/state mapping
  remains unresolved because the published claim endpoint uses a payment-based
  delivery window rather than a documented notification-based clock. The
  [exact discrepancy and prepared clarification](payluk-seller-claim-contract.md)
  are recorded; buyer-confirmed release remains available. The existing canonical safeguards must remain; no
  local timer may invent buyer notification or released cash.

Normal commission deductions are user-verified. Independent company receipt
reconciliation still requires its exact original-sale receipt; the owner report
is not substituted into financial accounting. Multi-line/item-isolation checkout
and mixed store-credit payment retain their documented application limits and
must not be advertised as generally supported by the current single-line adapter.
The advanced-refund deferral does not silently defer unrelated launch features.

## Verification and deployment

See [closeout evidence](../implementation/evidence/payluk-launch-closeout-2026-11-28.md)
for exact local results, and [manual testing](payluk-manual-testing.md) for setup
and the focused remaining refund exercise. Existing environment/key selection
works in both modes. Apply the current migration head, then use matching keys and
endpoints; no separate live implementation is required. The newly added c02c
migration and working-tree changes have not been deployed by this closeout.

Latest local evidence: [150 receipt/release checks](../implementation/evidence/payluk-receipt-release-safety-2026-12-02.md)
confirm the removal of the old Payluk timer without breaking buyer-confirmed
release or supported refunds. The published claim clock discrepancy was rechecked
on 2 December and remains unresolved.
