# T-04 mutual resolution: production and real-API validation passed

Recorded 2026-10-29. This follow-up clears the execution blocker in E-T04-004.
Backend d12d7b6 / Frontend a842c8f plus local cumulative T-04 changes; application,
migration and verification source exactly match the E-T04-004 SHA-256 snapshot.
No application or test changes were needed during this validation.

## Required validation

- Production `npm run build -- --webpack` with the session CA: **passed**, including
  TypeScript, static generation and 36 routes. The worker ran with the required
  execution permission; no dependency, product or security configuration bypass.
- Production frontend plus isolated actual API, Chromium command:
  `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --grep 'merchant catalog shares|store conversation survives|merchant declares pickup|paid item cancellation|paid revised price' --max-failures=1`
  **5 passed in 2.1 minutes**.
- Browser resolution assertions: merchant proposal and inability to self-accept;
  buyer acknowledgement required; a new statement makes the proposal stale and
  disables acceptance; a replacement proposal is reviewed; committed acceptance
  response is deliberately lost and retried with the identical URL/body; buyer and
  merchant show agreed/processing-pending; unrelated case remains open; balances,
  exact affected quantities and original escalation deadline are unchanged; no
  refund or release is claimed; missing CSRF rejected. Existing private-photo,
  ownership, case-link/draft and dark/mobile assertions also pass.
- Backend results from this exact source remain **955 passed, 5 broker-only
  skipped**, plus the focused 61-passing checks and disposable migration round-trip
  recorded in E-T04-004. They were not needlessly repeated for documentation-only
  updates. No new broker-only execution is claimed.
- Source hash match, whitespace and tracker validation: passed.

Build and browser logs are retained locally at
`/workspace/scratch/t04e-approved-build.log` and
`/workspace/scratch/t04e-approved-browser.log`.
Only regenerable build cache/standalone output was removed before browser testing
to preserve disk headroom; Elasticsearch was green. No service data, disk policy,
Compose ports or private settings changed. No external financial or notification
calls were made; accounts and provider facts are synthetic local fixtures.

## Scope boundaries

This validates mutual outcome agreement, not execution of refund, return or
release. Human support decisions and 48-hour review/new-evidence holds, complete
release coverage and affected-line fulfilment remain local T-04 work. Actual
financial execution/provider activation retain their existing module/deferred
boundaries. T-04 aggregate acceptance remains pending.
