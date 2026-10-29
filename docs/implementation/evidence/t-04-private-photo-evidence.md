# T-04 private photo evidence

Recorded 2026-10-29. Base Backend d12d7b6 / Frontend a842c8f plus cumulative
local T-04 changes; exact source hashes accompany this record. T-04 remains in
progress and aggregate acceptance criteria remain pending.

## Scope

Participant-owned case photo upload and authenticated download. Actual raster
validation, metadata removal, bounded WebP, rotating AEAD with attachment-specific
case binding, atomic encrypted payload/audit storage in configured PostgreSQL,
immutable rows, per-case/order caps and canonical same-byte replay. No public
catalog bucket/CDN, original filenames, raw photo persistence or financial effect.
The browser proxy preserves private download safety headers. Discussion controls
lock during uncertain uploads; the exact command/file can be retried safely.

## Validation

- Focused evidence and existing dispute checks before additional guard cases:
  **39 passed**. Final complete run includes the additional cross-case, whole-order
  capacity and authorization-before-decode checks.
- Complete isolated PostgreSQL/Redis/RabbitMQ/backend suite: **940 passed**, with
  one discovery index-allocation failure caused by the development disk watermark.
  After removing only regenerable dependency debug maps/bytecode and unused
  optional musl/WASM image binaries, the complete search/discovery subset passed:
  **21 passed in 7.43s**, including the previously blocked test. No disk threshold,
  service data, Compose port or private configuration changed. Elasticsearch green.
- Disposable migration script `scripts/verify_dispute_evidence_migration.py`:
  fresh upgrade, scope/audit triggers, empty downgrade to t04c, upgrade: passed.
  Integration tests enforce immutable evidence and cross-case database guards.
- Production Next.js webpack build with TypeScript: passed, 36 routes. Changed
  frontend ESLint/TypeScript, backend Ruff F and whitespace checks: passed.
- Real-API Chromium journeys: **5 passed in 2.0 minutes**. Revised-price/partial
  dispute flow includes a >64 KiB photo through the browser proxy; committed-response
  loss with identical URL/body retry; exactly one attachment; merchant/buyer
  download; private/no-store/no-sniff/sandbox/attachment headers; foreign-owner,
  cross-case and public-image 404; missing-CSRF403; identical downloaded bytes;
  unchanged financial balances and escalation clock; case-specific drafts and
  direct links; dark/mobile layout. Actual production frontend consumes the API.

Only synthetic local accounts, images and financial observations are used. No
external payment, refund, bank transfer, email, push or object-storage call occurs.
The file picker supports JPEG/PNG/WebP only; documents and videos are not supported.

## Remaining T-04 work

Mutually accepted resolutions, human support decisions with the 48-hour review
and accepted-new-evidence hold, complete authoritative release coverage and
item-scoped unaffected fulfilment remain local work. Post-dispatch cancellation
policy is still open. T-05 owns verified refund/return/stock execution; provider
activation remains user-deferred. A photo upload is evidence, not a decision,
completed refund or new escalation deadline.
