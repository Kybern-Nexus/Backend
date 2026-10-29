# T-04 local completion validation

Recorded 2026-10-29. Backend d12d7b6 / Frontend a842c8f plus cumulative
uncommitted T-04 changes. The accompanying source snapshot pins the tested code.

## Scope

See [the requirement and acceptance matrix](../../commerce/t04-provider-independent-completion.md).
This completes provider-independent cancellation, revised-deal acceptance, formal
quantity disputes, private discussion/photos, mutual outcomes, guarded human
per-item decisions/reviews, authoritative release coverage and final remaining
packing/handover. Decisions/agreements never claim completed financial execution.

The E-04 server-owned staff authority defaults to deny. Tests inject a scoped
synthetic authority only into isolated verification processes; they do not grant
browser users staff access or activate production administration.

## Verification

- Final isolated backend + RabbitMQ run: **983 passed, 2 failed** in 284.65s.
  Both failures were real Elasticsearch index-creation checks at the disk watermark.
  After deleting only regenerable `.next` build output and caches, the exact two
  failed checks reran **2 passed in 5.26s**. All 985 checks therefore pass across
  the full run and targeted rerun; this is not a claim of one clean 985-test run.
  Command: `PYTHONDONTWRITEBYTECODE=1 env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH .venv/bin/python scripts/run_local_broker_verification.py`.
  Rerun: isolated-environment pytest for
  `verification/test_discovery.py::test_real_elasticsearch_discovery_scope_and_current_db_rehydration`
  and `verification/test_search_media.py::test_real_elasticsearch_reorder_retry_rebuild_and_reconcile`.
- Production build: `NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack`
  **passed**, including TypeScript and 36 routes. Build output was later removed
  solely to recover local disk headroom after browser verification.
- Real-API Chromium: **5 passed in 2.8 minutes**.
  `PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --grep 'merchant catalog shares|store conversation survives|merchant declares pickup|paid item cancellation|paid revised price' --max-failures=1`.
- Disposable migrations: `scripts/verify_t04_completion_migrations.py` **passed**:
  fresh upgrade, f/g scope/audit trigger assertions, empty rollback to e and upgrade.
- Final changed-source ESLint, `tsc --noEmit`, Ruff F checks, source-hash match,
  whitespace and implementation tracker validation **passed**. Ruff excludes F401
  for historical Alembic metadata-registration imports, which intentionally register
  models by importing them; no import was removed to satisfy lint.
- Logs: `/workspace/scratch/t04-final-complete-backend.log`,
  `t04-final-search-rerun.log`, `t04-bound-final-build.log`,
  `t04-browser-final.log`, `t04fg-migration-roundtrip.log` and `t04-final-*`.
  Source snapshot matches 68 application/migration/script/test files.

The five browser journeys cover actual production UI/API contracts and synthetic
buyer/merchant accounts, not mocked product success. Lost-response tests verify
identical command replay for revised deals, evidence, mutual acceptance and human
review. Human-review recovery survives polling a superseding decision, preserves
the old uncertain command and requires a fresh acknowledgement for the new one.
They also check unauthorized staff actions, private evidence download protections,
unchanged proceeds, original clocks, fractional packing, stale scope rejection,
truthful order completion labels, and dark/mobile presentation without raw IDs.

Focused backend checks cover independent physical and financial quantities,
conserved kobo allocation, stale release intents, receipt causality, human clocks,
new-evidence assessments, original deadline maturity and packing-bound handover
codes (including stale-code and failed-attempt protections).

Two browser attempts exposed genuine product defects: unpaid/unfinished receipt
state could be labeled completed, and cancellation summary flags conflated packing
with dispatch pauses. Both were fixed; the existing behavioral assertions remain.
A later test initially checked for a simulated network failure before its fixture
had completed; it now explicitly synchronizes with that failure. Another run hit
the Elasticsearch disk watermark; only regenerable caches were cleared. No disk
threshold, service data, private env, Compose port or dependency lock was changed.

## Remaining boundaries

T-04 is **implemented**, not launch-verified. Real staff grants/workspace (E-04),
verified returns/refunds/settlement and stock restoration (T-05), external delivery
of notifications (E-05), custody/carrier onboarding and open post-dispatch/multiple-
shipment policy retain their explicit owners. Documents/videos are unsupported.
No live financial, model, email or carrier operation was used in verification.
Changes remain local and unpushed.
