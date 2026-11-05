# E-04 initial staff-access and case-workspace evidence

Recorded 2026-11-04 on Backend `ef9cd0b` / Frontend `b92bbdd` plus the attached cumulative source snapshot. E-04 remains in progress; this evidence does not pass any complete E-04 acceptance criterion.

The owner approved invited accounts, mandatory MFA, case assignments, separate permissions, no own-case adjudication and no direct support money movement. See [the policy, implemented contracts and remaining scope](../../support/staff-access.md).

## Current validated slice

- Final isolated API/identity/settings checks: **55 passed in 14.23s**. Tests exercise actual invitations and encrypted MFA, an RFC TOTP vector, persisted incorrect-code budgets through real cookie/CSRF HTTP requests, strict payloads, expired/session-specific elevation, concurrent replay, logout, revocation, operator recovery, assignment/unassignment, real case HTTP detail/queue/evidence-scope denial and an exact human decision retaining funds. Invited MFA-verified staff cannot adjudicate their own store case. Audit rewriting is rejected by PostgreSQL.
- The complete migration chain upgrades through `e04a20261104a`, performs an empty rollback and re-upgrades successfully in a disposable database. No developer database is dropped or rolled back. The isolated verification database was upgraded explicitly before the feature tests.
- Final real-API production browser: **1 passed in 51.0s**. The synthetic staff journey starts with ordinary-account denial, provisions an actual invitation, enrolls a real seed, independently calculates TOTP with Node HMAC, verifies support access and reload persistence, proves a second login requires its own MFA, verifies revocation closes the queue, confirms the seed leaves rendered HTML, and checks the 390px mobile viewport for horizontal overflow.
- Production webpack build with TypeScript and dynamic `/support`: passed. Changed-source ESLint, Ruff F, Prettier, whitespace and Compose configuration checks pass. The API-only MFA environment mapping preserves all user-selected ports.

Executed API command:

```sh
.venv/bin/python -B - <<'PY'
import os,sys,subprocess
from verification.isolation import isolated_environment
os.environ.update(isolated_environment(os.environ))
os.environ['MARTSPLAZA_INTEGRATION_TESTS']='1'
raise SystemExit(subprocess.call([sys.executable,'-B','-m','pytest','-q','--tb=short','verification/test_support_access.py','verification/test_human_dispute_reviews.py','verification/test_browser_sessions.py','verification/test_settings.py']))
PY
.venv/bin/python -B scripts/verify_return_migration.py
```

Frontend build/browser commands:

```sh
NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --grep 'invited support uses session MFA' --max-failures=1
```

All staff/users, MFA key material and case facts used in validation are synthetic. No real staff invitation, email, bank operation or provider call was made. The dedicated browser keyring exists only in the verification process configuration. Normal runtime configuration remains empty/fail-closed until an operator supplies its own keys and explicitly provisions actual staff.

## Remaining work

Current staff UI is read-only after MFA; decision/review mutation APIs use the existing domain contracts. Staff action forms, moderation and financial reconciliation authority/UI, broader assignment/search/admin workflows, independent audit/runbook acceptance and remaining DEC-07 operational decisions still require implementation or actual owner acceptance. No legacy default-denied seam was globally enabled. Live financial/carrier and external notification integrations remain separately gated. No deployment or complete E-04 verification is claimed.

Final local logs: `/workspace/scratch/e04-final-api.log`, `e04-migration.log`, `e04-build-final.log` and `e04-browser-final.log`. Temporary RAM-backed build dependencies were restored after validation.
