# E-03 catalog read-model progress — 2026-10-30

E-03 is in progress. The approved merchant-dashboard.js/catalog-health and shelf-attention patterns were inspected; existing layout and navigation remain in use.

The prior dashboard counted only the first 100 products. `/api/v1/merchant/workspace/catalog` now reads whole-store SQL aggregates through the existing canonical merchant ownership boundary. Counts include every published/draft product; archived products are reported separately and excluded from the current-catalog total, matching the approved definition. Low-stock reporting considers active variants in unarchived products, uses exact on-hand minus reserved quantities and returns four named previews alongside the full count. No private pricing or financial totals are serialized.

The dashboard consumes this owner-only, private/no-store API. Failures/loading do not become zeroes or an empty-stock success claim. Stock previews retain exact decimal strings and base units. The existing threshold is five base units, matching the approved prototype; this change introduces no stock mutation or reservation authority.

Validation: real PostgreSQL integration covers 106 products, exact 0.5 kg remaining stock, archived/inactive exclusion, merchant/foreign-owner denial and the actual HTTP cookie/private-cache boundary. Frontend TypeScript/ESLint and changed-source Ruff F/whitespace checks pass. Browser/production-build acceptance of E-03 is still pending.

Remaining local work: canonical whole-store order queues and period sales reporting, decisions-needed, Marts activity, deadline integration and complete browser acceptance. Existing paginated recent lists must not be relabeled as whole-store counts. Proceeds and payouts continue using their authoritative accounting APIs and preserve provider-unavailable states; real provider activation remains T-03 scope. No E-03 acceptance criterion is passed from this initial slice alone.

## Operations reporting progress — 2026-11-04

The owner-only `/api/v1/merchant/workspace/operations` endpoint now supplies whole-store paid-merchandise reporting for 1, 7 or 30 store-local calendar days. It uses canonical paid timestamps and ledger merchandise allocations, exact minor-unit strings, and excludes delivery/charges. This is explicitly gross merchandise before refunds, not proceeds or net revenue. Bounded named paid-line previews are separate from aggregate totals.

Whole-store fulfilment queues exclude verified handovers and fully refunded quantities. Unsettled dispute-item facts determine the dispute count. Pending seller reviews and open assistant-controlled sessions are scoped to the owned store; these counts do not assert model availability. The dashboard consumes this endpoint rather than calculating sales/queues from its former 20-order page, and links pending Marts decisions to conversations.

Validation: six isolated PostgreSQL integration tests pass (7.29 seconds), including actual funded ledger reporting, unpaid-checkout exclusion, calendar-period exclusion, and verified handover leaving the work queue while retaining gross sales. Existing catalog scale/isolation/HTTP tests also pass. Frontend ESLint and TypeScript checks pass. Production build/browser acceptance, broader settlement/decision tests, deadline integration and remaining operational workspace work are still pending; E-03 remains in progress.

## Superseded by completion — 2026-11-04

The local remaining-work lists above describe earlier slices. E-E03-001 and [the completion report](e-03-completion.md) record final provider-independent implementation, 109 API/accounting/deadline/refund checks, 13 telemetry checks, the production build and five successful real-API browser journeys. Only the named external activation dependencies remain.
