# Payluk refunds after buyer-confirmed release

Recorded 27 November 2026. Backend base `3e34447`, Frontend base `5114783`, plus
this working tree. This is scoped implementation/local acceptance within fixed
Payluk checklist item 2, not blanket completion or actual provider settlement.
The owner's approved retained-commission and seller-fault policies are unchanged.

## Implemented behavior

- The original wallet refund worker reads the original completed/closed standard
  escrow, then its exact original seller credit. Immutable sale/payment bindings,
  parties, currency, identity, amounts, original fee, collected commission and
  timestamps must reconcile. A completed status alone cannot authorize cash.
- Approved whole or partial quantities within the original single-line sale can
  use the merchant funding/fee-confirmation flow after buyer-confirmed release.
  No new dispute or refund write is sent to an already closed escrow.
- Sources use this case's held/disputed funds first, together with its actual
  reversible, uncollected commission; remaining needs use eligible seller available
  proceeds. Another refund's encumbered funds are excluded. Collected company cash
  is retained and cannot be borrowed as seller money. Source reservations are
  frozen and their aggregate per item is verified before execution.
- A protected ₦10,000 refund with ₦200 retained original fee and ₦500 collected
  commission still returns ₦10,000 to the buyer wallet: original seller funds
  cover ₦9,300 and the seller funds the remaining ₦700. The recorded company
  receipt stays intact. An approved voluntary return instead pays the explicitly
  accepted ₦9,300; without a collected company charge its net refund is ₦9,800.
- The existing submit-once wallet transfer and canonical seller-debit/buyer-credit
  requirements remain. A safe zero-fee failure returns each original reservation
  to its original account, including reversible commission; it does not turn all
  returned money into seller available cash. Contradictions stay under review.
- A new original release fingerprint and explicit funding kind are immutable.
  Source/fee/receipt changes stop execution. Original-fee quote hashes and old
  contractual terms are preserved. Legacy refundable company-revenue obligations
  cannot be silently converted into the new retained-revenue policy.
- Transfer progress no longer takes a buyer-row lock after commerce locks; cash
  credit only increases availability. Later reconciliation holds acquire the
  buyer lock first and serialize with withdrawal changes. Authenticated original
  binding reads can validate immutable history without inverting those locks.
- Merchant API metadata distinguishes verification from funding readiness. The
  existing approved card and shared confirmation dialog show status and poll while
  verification runs, then expose fee review; review-required cases offer no fresh
  payment. Public order/refund references are used, never provider/customer IDs.

## Evidence

- Final combined financial regression: **387 passed, 1 existing opt-in browser
  case skipped**. It includes original/released refunds, exact transfer contracts,
  bank withdrawals, voluntary fees, same-store credit, original bindings, release,
  seller payouts and durable payout dispatch.
- Separate existing-quote migration compatibility: **1 passed**. The migration
  was rolled back/upgraded with a real quoted original-fee command; its exact
  consent hash survived and confirmation still succeeded. New released-history
  downgrade refusal is covered by the combined suite. Empty Alembic rollback/
  upgrade is also verified on isolated `backend_verify`, ending at `c02c20261126c`.
- Browser component/control suite: **26 passed**, desktop and mobile. The added
  cases test verification polling and suppression of premature payment actions.
  Type checking, clean lint, Next.js and Vinext/Cloudflare production builds passed
  before the environment restart; frontend runtime code was unchanged afterwards.
- Application security Ruff, focused Python error checks, diff checks, tracker
  generation and release-map validation passed. Exact commands are in E-C02-041.

PostgreSQL tests use real isolated transactions, original paid-order/refund
fixtures, canonical-contract simulators and concurrent buyer locks; external
provider HTTP is blocked. Browser tests use explicit HTTP fixtures with the real
component and transport. The readiness route is also checked with actual database
state and private response headers. No provider financial write, production data
migration, deployment or bank receipt is claimed by these tests.

The broad run exposed a test's assumption that one deadline batch must contain
its recovery event. The helper now advances bounded dispatcher ticks to that exact
persisted event. An explicit 105-older-deadlines test verifies recovery still
submits once, looks up once and clears its processing reservation. Production
batch limits and all financial no-resubmission assertions are unchanged.

## Remaining fixed checklist scope

Item 2 remains **in progress**: cases already requiring financial review,
including fully withdrawn original proceeds, still need the complete seller-debt
funding/review-resolution protocol. Conflicting original sources and historical
company-funded reversals retain their existing conservative review boundary.
This slice does not create top-ups, credit or an administrative money bypass.

Item 3 still owns seller-requested notice/24-hour claims, ongoing held-escrow item
isolation and actual commission/waiver cash routing. The new path verifies buyer-
confirmed `COMPLETED`/`CLOSED` release and does not guess the claim mapping.
Actual new transfer receipt/failure and complete provider lifecycle acceptance
remain item 5. No new blanket provider-confirmation blocker is introduced.
