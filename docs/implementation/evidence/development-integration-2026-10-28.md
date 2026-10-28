# Development integration review — 2026-10-28

Integrated Backend `cb4e681` and Frontend `ff8dd84` development updates with the
preserved local T-03 work. The user's merchant workspace layout and approved
handover remain the UI source; Compose ports and private configuration were
preserved. Exact cumulative source hashes accompany this report.

## Corrections

- Block browser/anonymous access to arbitrary notification and email publishing;
  trusted internal account verification/password reset delivery is unchanged.
- Apply pickup/delivery queue filtering before server count and pagination.
- Use private authoritative payout eligibility, exact string-kobo money and honest
  unavailable states; public store verification never authorizes withdrawals.
- Keep the approved seller shell, canonical payouts page, bounded recent-order
  reporting, real product quantities and accessible availability controls.
- Preserve complete stock movement commands across uncertain retries; use the
  actual base unit rather than the first configured selling package.
- Restore configurable selling priorities, large-order thresholds and reservation
  duration. Reflect the selected negotiation's controller; preserve explicit
  offer context and access to structured offers and seller reviews.
- Display the server-bound deal summary before acknowledgment. Payment-only
  acceptance does not claim stock reservation. A failed cart add retries the cart
  operation after confirmed acceptance without accepting a second time.
- Correct feed navigation to **Choose options** for incomplete selections; reserve
  **Add to cart** for the actual cart mutation. Assert the feed never presents an
  Add to cart navigation link.
- Remove fabricated unread counts/support capabilities, stale placeholder
  success claims and the remaining lint baseline allowances.

- Align visible negotiation-assistant naming with **Marts**; retain existing
  internal API discriminators for compatibility.

- Keep post-deal chat open: both composers detach new messages from a closed
  negotiation while preserving its immutable history and rejecting explicit
  closed-scope commands. Buyer/seller after accepted/manual closure regression
  plus notification boundary: **6 passed**.

## Verification

- Full backend/broker run: **844 passed**, one Elasticsearch test failed while
  a concurrent frontend build exhausted disk watermark headroom. After removing
  only regenerable Next build cache, that real Elasticsearch case and the new
  pickup-filter/notification authorization checks passed: **4 passed**.
- Production Next.js webpack build and TypeScript: **passed**, 36 routes.
- Full frontend ESLint: **passed**, no baseline allowances.
- Final real-API browser suite on the Marts-branded production build: **30 passed**.
  Final message-retry correction rebuilt and focused regression/setup: **2 passed**.
  Includes actual stock retry, one-time acceptance/cart retry, cart behavior,
  cancellation, pickup, partial receipts, proceeds/history and error boundaries.

Only synthetic local accounts and trusted synthetic provider observations were
used. Live custody, KYC/bank/quote/SDK/signature acceptance, settlement and actual
notification delivery remain deferred. Public financial gates remain disabled.
T-04 dispute quantity coverage, E-04 staff authority and E-05 delivery evidence
remain explicit module dependencies; this is not live financial acceptance.
