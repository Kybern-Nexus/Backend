# Seven December review fixes — 5 December 2026

Scope: Backend 1f9db49 and Frontend 79a4b41, following the owner's request to fix
all seven reported issues. Provider fees, money movement and negotiation policy
are unchanged. No live accounts or credentials were used for acceptance.

1. Marketing credentials: Frontend removes `.env.marketing.local` from tracking,
   explicitly ignores it and adds a blank example. The local ignored copy remains
   private. Password rotation and coordinated old-history removal remain external
   security follow-up; deleting the current file does not revoke earlier exposure.
2. Order references: buyer detail keeps public references in URLs but uses the
   returned order ID for availability/cancellation. Review eligibility/submission
   first resolve the buyer-owned order, preserving server ownership checks.
3. Store identity: migration `d02s20261205` persists a uniquely indexed slug.
   PostgreSQL allocates suffixes under a short creation mutex, handles natural
   suffix collisions and UUID-shaped names, and backfills existing stores in a
   stable order. Name edits preserve URLs. Public lookup uses the index, and the
   sitemap includes canonical slugs. The frontend never invents slugs from names;
   missing canonical data uses the safe ID/redirect route. Populated downgrade
   refuses to discard public URL mappings.
4. Styled select: menus leave the aria-hidden input subtree while staying inside
   native dialogs when necessary. The approved styles remain. Visible/enclosing
   labels retain associations; the native shared Select is restored for callers
   needing its native/ref contract. Desktop/mobile tests can find/select options.
5. Feedback: auth/store/product contexts again use the shared notify/ToastViewport;
   the unused react-hot-toast dependency is removed from manifest and lockfile.
6. Merchant reads: opening the loaded thread or displaying new messages posts the
   read cursor and refreshes badge/list queries. Buyer list invalidation follows
   the same read acknowledgement.
7. Cursor races: atomic INSERT ON CONFLICT with GREATEST prevents duplicate first
   inserts and backwards movement. Cursors remain per-user and do not advance
   negotiation authority/activity versions.

Validation used isolated backend_verify PostgreSQL/Redis and an isolated `/tmp`
frontend checkout with locked dependencies; no production database/provider was
used. The existing backend selection passed **99 tests, one opt-in test skipped**;
the final seven targeted tests passed separately, including concurrent store/read
creation and populated downgrade protection. The store SEO privacy test now checks
its explicit public id/slug allowlist and verifies suspended/deleted identities
are excluded by ID rather than relying on dictionary-shape inequality.

Browser validation passed **40 existing controls/refund/courier checks plus eight
new review-fix checks**, on desktop and mobile. New cases render the actual order,
review, merchant-inbox and modal-select components with deterministic HTTP fixtures.
They validate UUID financial URLs, actual review submission, read acknowledgement
and accessible selection in a native modal. These checks are included in CI through
`npm run test:controls`.

Frontend: **41 unit tests**, TypeScript and Next.js production build passed.
Security Ruff and whitespace checks passed. Lint caught a missing viewer dependency
in the buyer read effect; that dependency was corrected, rather than adding a
baseline allowance. The new migration also passed the disposable empty → head →
pre-P-02 baseline → head rehearsal. No source check depends on test-only provider keys.

Commands:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_december_review.py verification/test_catalog.py verification/test_public_catalog_security.py verification/test_conversations.py verification/test_guest_conversations.py verification/test_conversation_security.py verification/test_notification_smtp.py verification/test_store_availability.py verification/test_store_logos.py --tb=short
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_december_review.py --tb=short
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/verify_dialogue_migration.py
.venv/bin/ruff check --config ruff-security.toml api main.py
npm test
npm run lint:baseline
node_modules/.bin/tsc --noEmit --incremental false
NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt NODE_OPTIONS=--max-old-space-size=4096 node_modules/.bin/next build --webpack
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:controls
```

Deployment order: backend migration/API first, then frontend. Local setup should
run its normal migrate service before starting updated API/workers. This evidence
closes the seven scoped code findings, with credential rotation/history cleanup
explicitly retained under R-03. It does not clear provider, recovery, operational
or live-language release gates. Frontend's guide documents the owner follow-up.

## Integrated upstream changes and CI follow-up

The fixes were rebased onto the owner's concurrent Backend dd7d50e and Frontend
1a1b179 updates, preserving the new Payluk milestone work, store picker/navigation
and error screens. The merged frontend passed TypeScript, all eight new browser
checks and a fresh production build. Frontend hosted CI run 47576775175 passed
verification, dependency audit, secret scanning and Cloudflare deployment.

Backend hosted run 47575853292 found two failures: older financial downgrade tests
attempted the entire downgrade chain, so the new storefront guard stopped them
before their intended commission guard. The tests now invoke their exact financial
migration under Alembic Operations, retaining the original archival-error assertions
and head/evidence preservation check. No production guard or business rule was
removed or relaxed. Both financial test modules plus the seven new store/cursor
regressions passed: **57 passed in 46.07s**. The rebased conversation/SMTP selection
also passed **33 tests, one opt-in skip**. Hosted backend verification/deployment
must rerun before the migration is considered deployed.

A sanitized frontend development-history mirror is prepared separately: the file
tree matches the published code and the credential file occurs in no rewritten
commit. Only development is affected in the source; other shared branches need
no rewrite. It has not been force-pushed. The review manifest is outside the code
repositories at `/workspace/martsplaza-history-cleanup-review.json`; it records the
old/new heads and a lease-protected single-branch push, without credential values.
