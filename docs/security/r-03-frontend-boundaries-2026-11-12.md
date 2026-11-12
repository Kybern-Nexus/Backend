# R-03 frontend server boundaries — 2026-11-12

Engineering evidence E-R03-007; independent assessment remains pending.

## Changes and scope

R03-S11: the server API URL helper checked the prefix before URL normalization.
Extracting the original helper from Frontend 2ef0ee6 and injecting the default
origin reproduces `/api/v1/../../metrics` resolving to `/metrics`. The configured
host remained fixed; this is not evidence of an exploitable external route or
cross-host SSRF. The revised helper validates normalized and once-decoded paths,
rejects fragments/control characters/backslashes, and retains legitimate callback
queries unchanged. Invalid configuration errors have fixed messages without
native URL input or cause properties.

The server-only wrapper still owns environment and cookie access. Session
transport preserves no-store, redirect rejection, timeout and access-cookie-only
forwarding. Native fetch/JSON errors are replaced with a fixed error without
response excerpts or attached causes. The locations route now catches session
failures within its existing manual-entry fallback and sends private/no-store
with Cookie/Origin variation, including errors. There are no layout changes.

Read-only inspection of the order download confirms it serializes the existing
authorized order DTO into a local Blob. No export serializer was changed. This
slice does not constitute exhaustive export or deployed cache acceptance.

## Validation

- Node 24.22.0: `npm test`: 31 passed, zero failed (18 new URL/session checks).
- `npm run type-check` and `npm run build`: passed.
- `npm run lint:baseline`: clean, no baseline allowances; changed-file Prettier
  check and whitespace check passed.
- Real PostgreSQL/API browser checks: 2 passed in 17.4s using
  `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --grep 'merchant pages require a server-validated session|real cookies are HTTP-only'`.
  Verified sign-in/logout private HTTP-only cookies and merchant SSR session guard
  with absent credentials in HTML. Synthetic accounts are cleaned by the harness.
- Unit failure injections cover upstream errors, redirects, malformed JSON and
  thrown transport failures; they are not live service-fault HTTP acceptance.
  The locations HTTP failure path was not fault-injected in a browser.

No backend application source, database schema, dependencies or provider settings
changed. Backend full regression from E-R03-006 remains the relevant unchanged
baseline; it was not rerun for frontend-only changes. Actual collector/CDN,
remaining provider payloads, CI/secret/image/lifecycle review and independent
security assessment remain open under R-01/DEC-07.
