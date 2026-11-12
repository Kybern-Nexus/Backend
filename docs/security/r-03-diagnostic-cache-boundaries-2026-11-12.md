# R-03 diagnostic export and response-cache boundaries — 2026-11-12

Scope: Python stdout/OTLP log sanitization and the browser response-cache
middleware. Existing trace/metric canaries are retained in the focused regression.
This is local engineering acceptance, not deployed collector/CDN or independent
security certification.

## R03-S09 — reserved diagnostic fields bypassed redaction

The formatter dropped raw messages, exceptions and arbitrary extras, but accepted
`request_id` from any log record. A record claiming an HTTP event could also
supply an arbitrary route field. Synthetic private canaries reached both JSON
formatting and a real in-memory OTLP log exporter through those reserved fields.
This demonstrates an export-boundary weakness; production data exposure was not
established.

Only the HTTP diagnostic middleware now marks its HTTP records with a private
in-process source marker. Other records cannot gain HTTP fields by copying the
logger name or event label. The marker is never serialized/exported. Server-owned
request context takes precedence; a genuine middleware record can retain its
captured correlation after context teardown, subject to a bounded lowercase-hex
format check. Arbitrary record-supplied correlations are ignored, even if they
look valid. Genuine route-template, method, status and trace correlation remain
available; raw URL/query/header/body fields are not introduced.

A dictionary-valued event could also raise during the OTLP handler's membership
check before its exception boundary. Non-string events now format generically
and are ignored by that exporter without interrupting the caller. This does not
make logging a durable business/audit dependency or a sandbox for malicious
Python code. The in-process marker is not designed for transporting raw Python
LogRecords across processes; current stdout and OTLP paths sanitize locally.

## R03-S10 — cache boundary dropped variation and trusted cookie issuers

Credential-bearing requests already forced private/no-store responses, but
replaced existing `Vary` fields with Cookie/Origin, discarding content-negotiation
and wildcard variation. A cookie-free request could receive a cacheable response
setting a cookie if an inner handler omitted or contradicted its private policy.
This was reproduced with controlled ASGI responses, not a demonstrated cache leak
from a deployed current cookie-issuing endpoint.

The boundary now merges existing variation fields with Cookie/Origin,
deduplicates case-insensitively and preserves `Vary: *`. Any response setting a
cookie inside this boundary is forced private/no-store regardless of incoming
credentials. Cookie-free public responses retain their explicit public-cache
policy, preserving the managed-media cache path. Cookie values and flags are
preserved for the intended client, not emitted into diagnostics. Middleware order
and deployed caches still need their own acceptance.

## Executable acceptance

`verification/test_diagnostic_security.py` uses synthetic reserved-field canaries,
actual formatter/OTLP handler and SDK in-memory exporter, plus pure ASGI response
frames. It tests arbitrary/provider and forged diagnostic logger names, invalid
and valid-looking correlation values, genuine server-context precedence,
malformed event isolation, cookie/authorization cache enforcement, multi-value
variation, wildcard variation, new-cookie responses and a positive public-cache
control. No live exporter or external service receives canary data.

Existing diagnostics/telemetry tests additionally verify middleware-generated
correlations survive context cleanup, private exception/query/header canaries do
not enter traces/logs/metrics, and diagnostic/export failures are bounded. Their
passing result is not a new claim that every application call site or external
instrumentation/export configuration has been assessed.

The original classes were loaded only into an isolated verification process:
nine checks fail on canary/cache assertions or the expected malformed-event type
error, while the cookie-free public-cache control passes. The proof checks exact
outcome counts and absence of fixture errors without rewriting application files.

## Remaining review

Review other export/financial/provider payloads, frontend SSR/data cache paths,
actual collector/sink permissions and retention, edge/CDN enforcement, and
CI/action/secret/image/lifecycle controls. The Next API proxy's existing no-store
transport/credential allowlist and cookie-free managed-image special case were
inspected; this does not certify deployed CDN purge/revocation or arbitrary
third-party instrumentation. Independent assessment and R-01/DEC-07 gates remain
open. No schema migration, service configuration or frontend source change is
required for this slice.

## Recorded validation

- Full backend/broker regression: **1,400 passed in 422.23s**.
- Final diagnostic/cache/SDK-focused regression: **29 passed in 1.22s**.
- Original-class comparison: **nine expected canary/cache/type failures and one
  passing public-cache control in 0.58s**, without fixture errors or source
  rewrites. The proof checked expected outcome counts and failure categories.
- Real-API HTTP-only cookie/private-response/logout-revocation browser journey:
  **1 passed in 14.9s**, unchanged Frontend `2ef0ee6`.
- Changed-source/new-test Ruff and format, exact hashes, tracker/coverage and
  whitespace checks passed. The adjacent snapshot pins final middleware,
  diagnostics, reviewed telemetry and tests.
