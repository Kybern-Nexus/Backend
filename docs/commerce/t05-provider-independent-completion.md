# T-05 provider-independent completion

The local return/refund lifecycle uses PostgreSQL audit facts and real browser
API contracts. Live bank/custody/carrier adapters and staff authority remain
default-denied pending their separate acceptance gates.

## Physical scope and settlement

Unsubmitted physical handover pauses when an affected-quantity refund is
prepared, uncertain, pending, failed or quarantined. The order lock serializes
refund preparation with dispatch/pickup. Database triggers also reject a raced
handover and packing quantities that include already refunded goods. A verified
quantity refund changes the packing version and requires review/repacking.

Authenticated preparation/collection-deadline cancellations also create exact
item refund sources. Existing legacy intents can be repaired idempotently when
the coordinator runs. Linked source rows name the original guarded lifecycle
event; a public request cannot manufacture that authority. Existing waits end
under the whole-order cancellation intent. Quantities still in item cases wait
for those cases; newly freed quantities enter the cancelled order's refund scope
without duplicating an earlier source. SQL guards exclude both prior refunds and
active case/cancellation quantities.

Actual dispatch/pickup is immutable physical history. A later refund never
rewrites the parcel that left the store. Recorded bank credits retire only their
exact purchased quantities and rebase future release entitlement. Inventory
restoration remains a separate inspected outcome, not a side effect of agreeing
to a refund. A waived return supplies no physical receipt or restocking authority.

Customer completion is separate from payment status and merchant payout.
An order originally paid remains `paid` in its payment history. Completion uses
settled refund quantities plus authoritative receipt coverage of the remaining
goods. Fully refunded quantities can finish without a fabricated delivery;
partial refunds cannot finish while other goods remain unconfirmed. The buyer
sees Refunded/Completed as appropriate, and settled cases leave the merchant's
attention queue. All case quantities are checked, including paginated history.

## Controlled recovery

`refund_reconciliation.apply` is internal and defaults to denied authority.
There is no browser endpoint or client role/flag that can assert finality. A
trusted verifier must authenticate partner evidence and the authorization for
the review locally, binding the original provider, refund reference, amount,
beneficiary digest and observation time. Network retrieval happens before the
locked transaction. Full account details and tokens never enter review evidence.

Each accepted review is immutable and increments the operation's guarded audit
generation. The supported actions are:

- `resume_lookup`: look up the original operation, never submit it again. Three
  reviewed resumptions are allowed, each within a bounded lookup budget.
- `confirm_paid`: record exact original-beneficiary bank credit, once, with a
  balanced journal and the complete quantity settlement in the same transaction.
  Exhausted lookup budgets cannot prevent recording authoritative final credit.
- `close_unpaid`: permit replacement only with explicit verified final no-credit
  evidence and no existing bank payment or settlement. Failed transfers keep
  their funding reserved until this finality is established.

Contradictory later evidence preserves an already recorded bank payment. A late
credit contradicting a final no-credit report quarantines an active replacement
without violating source uniqueness or silently submitting more transfers.
Retries of the same review are idempotent. Database guards reject unaudited
review generations and successful bank states without their journal/settlements.

Human return-problem decisions retain their own explicit 48-hour review window.
A reviewed receipt acceptance reuses physical evidence; a replacement arrangement
creates a fresh, scoped phase for the remaining goods; a waiver enables refund
eligibility without claiming that goods were returned. Old physical facts remain
auditable in every path.

## Browser validation and fixture isolation

`verification/browser_refunds.py` is available only to the isolated browser
process/CLI and asserts `ENVIRONMENT=test` and database `backend_verify`. It is
not included in the runtime Docker image. It registers only the synthetic paid
profile, makes no external requests and has no public activation endpoint.
Production registries remain empty until actual adapters are accepted.

The browser scenario uses cookie sessions/CSRF and the real endpoints for bank
directory, encrypted name resolution, acknowledgement/confirmation, refund
status and stock assessment. Lost responses retry the same immutable command.
Merchant responses omit buyer bank identity. A confirmed account alone never
claims that money has been sent. Only the synthetic trusted financial result
drives the actual journal/settlement path used by the UI.

## Remaining external acceptance

| Dependency | Required evidence before activation |
| --- | --- |
| Payluk / custody partner | Accepted item-level custody/refund/finality protocol; exact bank-name/beneficiary contracts; seller-paid fees and partial refund behavior; authenticated callbacks/lookup; statement reconciliation and sandbox acceptance |
| GIGL | Accepted Akure serviceability and booking; authenticated return delivery/pickup proof binding to accepted arrangements; real operational support |
| E-04 staff authority | Real staff permissions and review workspace wired to the default-denied internal authority contracts |
| E-05 notification delivery | Accepted external push/email delivery and escalation evidence; local durable events do not prove delivery |

These gates do not leave local refund/dispatch safeguards, recovery contracts,
order classification or synthetic bank/stock UI validation as deferred work.
Provider activation is not authorized by passing synthetic tests.
