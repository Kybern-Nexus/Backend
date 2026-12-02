# Payluk withdrawn-proceeds refund financing

Recorded 28 November 2026. Backend base `3e34447`, Frontend base `5114783`,
plus the released-refund and financing working tree. Fixed checklist item 2
remains in progress. This report extends E-C02-041; its earlier withdrawn-proceeds
limitation is superseded only for the exact approved no-return cases below.

## Implemented and locally verified

- An approved no-return refund whose sole blocker is the verified original-sale
  shortfall can use other eligible proceeds belonging to the original merchant.
  Generic refund eligibility remains false. The separate financing flag permits
  original completed escrow/seller-credit verification and explicit fee consent;
  an open escrow cannot use this path. Existing normal frozen plan shapes remain
  unchanged. No external top-up, unsecured credit or administrative bypass exists.
- Seller-fault refunds preserve the full approved buyer entitlement and charge
  retained original fees/collected commission to the seller. Voluntary refunds
  use the buyer's explicitly acknowledged deductions. The real buyer refund card
  supports this acknowledgment while financing is pending, without claiming cash.
- A quote reserves eligible funds only after merchant confirmation. Case review
  clears only after canonical seller debit, buyer credit and balanced settlement
  evidence. Original receipts, collected commission and accepted store credit
  cannot be overwritten or paid twice.
- Physical-return prerequisites, fresh support requests, financial holds, payment
  recovery, commission changes and payout reconciliation block financing. A new
  hold after quoting gives a conflict response without a payment write; a hold
  after confirmation preserves the reservation for review. The private readiness
  API suppresses confirmation on stale quotes.
- Later adverse transfer evidence restores case financial review and holds buyer
  cash. This does not resend the transfer or erase its original evidence.

## Verification

- Combined isolated PostgreSQL financial suite: **411 passed, 1 existing optional
  browser case skipped**. Exact command is in E-C02-042. Coverage includes released
  and withdrawn-proceeds financing, whole/partial quantities, seller-fault and
  voluntary fees, physical-return prerequisites, fresh support requests, changed
  holds before/after confirmation, later transfer reversals, wallet withdrawals,
  credit exclusion, original bindings and durable seller-payout dispatch.
- Real component/control browser fixtures: **30 passed**, desktop and mobile,
  including explicit buyer fee acknowledgment for financing-only plans and no
  consent action for unapproved plans. Tests assert one exact consent request and
  no fabricated wallet credit. The isolated Vite fixture substitutes Next's client
  environment flags; production runtime configuration is unchanged.
- Frontend type checking, lint baseline, Next.js production build and
  Vinext/Cloudflare production build: passed.
- Application security Ruff, diff checks, tracker generation and release coverage:
  passed. Migration scope remains c02c20261126c, with compatibility/rollback evidence
  in E-C02-041; no additional migration was introduced by this financing extension.

Provider I/O is synthetic and externally blocked in the PostgreSQL suite. Browser
HTTP fixtures exercise real UI components. These checks establish application
behavior, not actual Payluk settlement, deployment or bank receipt. No production
financial write or production database migration was performed.

## Remaining work

Item 2 still includes physical-return shortfall/review financing, conflicting
original funding sources and historical company-funded reversal obligations.
Insufficient merchant proceeds remain owed; cash is never invented. Hard holds
must be reconciled, not waived by this workflow.

Item 3 still owns seller-requested 24-hour notice/claim mapping, held-escrow item
isolation and actual commission/waiver cash routing. Item 5 records actual provider
transfer/failure acceptance and the complete provider-backed lifecycle. Meeting
confirmations remain accepted rather than being reopened as blanket blockers.
