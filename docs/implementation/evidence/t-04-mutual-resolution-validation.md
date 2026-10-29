# T-04 explicit mutual resolution: validation incomplete

Recorded 2026-10-29 on Backend d12d7b6 / Frontend a842c8f plus cumulative local
T-04 changes. Exact source hashes accompany this record. This evidence records a
blocked validation attempt, not completed browser or aggregate T-04 acceptance.

## Implemented

Immutable proposals for refund without return, return for refund or keeping goods
without refund, covering exact original case quantities. Strict counterpart
acknowledgement, latest-proposal/entry checks, consent audit, canonical retry,
case-locked concurrency, truthful processing-pending state and unchanged holds.
New case activity stales pending proposals; later activity cannot rewrite an
accepted agreement. Financial-review flags persist and no refund, release, stock
change or bank transfer is inferred. Durable escalation skips agreed cases.

The frontend has real API proposal/acceptance controls, explicit acknowledgement,
frozen reviewed terms during uncertain responses, exact-command retry, case
mutation locking and agreed-but-pending labels. Existing attention-queue copy was
corrected to avoid claiming formal disputes are unavailable.

## Passed checks

- Focused resolution/dispute/photo integration: **61 passed in 27.55s**. Includes
  each outcome, opposite-party approval, strict acknowledgement, same-command
  replay after later activity, changed-command rejection, stale statements/photos/
  escalation, superseding proposals, foreign ownership, concurrency, immutable
  audit and no automatic late escalation or money movement.
- Full backend integration via `scripts/run_verification.py --integration`:
  **955 passed, 5 skipped in 208.92s**. Skips are broker-only opt-in checks; this
  invocation does not claim a new live broker verification.
- Disposable `scripts/verify_mutual_resolution_migration.py`: head upgrade,
  proposal/acceptance scope/audit triggers, empty rollback to t04d, upgrade: passed.
- Changed ESLint, standalone TypeScript noEmit, backend Ruff F, whitespace and
  tracker/source-hash checks: passed.

## Production/browser validation blocker

Production-build execution was canceled before launch. A build attempted inside
the sandbox fails with `Could not parse output from TypeScript's --showConfig`.
The Next.js child-CLI diagnostic receives empty stdout while direct tsc showConfig
works; a minimal child spawn reports EPERM. No product or dependency code was
changed to bypass that execution restriction. The execution transport also briefly
disconnected; the backend integration run survived and completed successfully.

The prepared five-journey browser command includes merchant proposal, a new buyer
statement staling it, refreshed proposal, strict buyer acceptance, lost committed
response/retry, unchanged balances/scope/deadline and agreed labels on both sides.
It **has not run against a production build of this revision**. Earlier photo
browser results apply only to the earlier source snapshot. Finish build and browser
validation before accepting or pushing this slice as verified UI.

Human decisions/review windows, complete release coverage and affected-line
fulfilment remain local T-04 work. Provider activation and actual financial
execution remain the user's previously recorded deferrals/module boundaries.
