# E-04 staff decision/review controls — progress evidence

Recorded 2026-11-05. Backend `ef9cd0b` / Frontend `b92bbdd` plus cumulative E-04 source; the attached SHA-256 snapshot identifies the actual tested files. This follows E-E04-001 and does not claim complete E-04 acceptance.

## Scope

The assigned-case response supplies a current opaque `case_version` before the first decision. The staff UI requires an explicit outcome for each named affected item/quantity, rationale and confirmation. Review requests have separate accept/reject assessment forms and rationale. Permissions, live MFA/session state and assignment are checked by the server before and after the order lock; these are human case outcomes, not money transfers.

Confirmation pins the displayed case version. New buyer activity followed by refresh clears effective confirmation and requires staff to review/reconfirm. Submission freezes the command identity, version, scope and text. An uncertain response keeps those values for an unchanged retry, while blocking fresh actions/navigation that would discard the pending command. A read outage retains the retry control and disables new actions. Acknowledged writes remain acknowledged even if the subsequent read fails. Successful actions clear their input/confirmation state. Rationale labels are explicitly associated with their controls and use the approved semantic form/focus styling.

## API validation

**18 passed in 18.10s** across staff-access and human-dispute-review checks. The new actual HTTP test verifies cookie/CSRF protection, rejection of client staff flags, stale-version rejection, one decision on identical retry, changed-command rejection, a changed read version, unchanged item balances and immediate denial after decision permission is removed. Earlier E-E04-001 covers session/enrollment/assignment/revocation and migration acceptance; no new schema migration was introduced in this slice.

```sh
.venv/bin/python -B - <<'PY'
import os,sys,subprocess
from verification.isolation import isolated_environment
os.environ.update(isolated_environment(os.environ))
os.environ['MARTSPLAZA_INTEGRATION_TESTS']='1'
raise SystemExit(subprocess.call([sys.executable,'-B','-m','pytest','-q','--tb=short','verification/test_support_access.py','verification/test_human_dispute_reviews.py']))
PY
```

**Final production-browser acceptance: 5 passed in 4.3m.** The paid-order journey uses invited, assigned and MFA-verified staff to record the initial case decision and assess the subsequent review request. It verifies new buyer evidence clears confirmation, interrupts an actual committed HTTP 201 decision response, forces a case-refresh 503, retains the same retry body, restores readback and confirms the human outcome. Existing checkout/refund/stock/review/photo assertions all remain.

Production webpack/TypeScript build passed. Source Ruff F, ESLint, Prettier, whitespace and tracker checks pass. All participants, keys, purchases and staff grants in verification are synthetic; there were no real invitations, provider operations or transfers.

Frontend commands:

```sh
NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --grep 'merchant catalog shares|store conversation survives|merchant declares pickup|paid item cancellation|paid revised price' --max-failures=1
```

The first browser attempt exposed a controlled-textarea label lookup problem; labels were made explicit. Further review added version-bound confirmation and preserved pending commands across refresh errors; the final browser selection includes these checks rather than weakening the retry/checkout assertions. Existing synthetic concurrent-human fixtures are retained for the earlier participant-review race; the initial decision and the subsequent fresh review assessment now use invited, assigned, MFA-verified staff through actual UI and HTTP routes.

## Still unfinished

E-04 remains in progress. Scoped moderation/reconciliation authority and screens, fresh return-driven revision acceptance, broader operator assignment/search/admin workflows, actual staff runbook exercises and the remaining DEC-07 owners/SLOs/independent assessment are unfinished. Existing legacy authority seams and live provider transfers remain disabled. This evidence does not certify a production staff service or the whole E-04 acceptance checklist.

Logs: `/workspace/scratch/e04-actions-api.log`, `e04-actions-build-final.log` and `e04-actions-browser-accepted.log`. Diagnostic attempts are retained separately; the named steps located the assessment select-label problem without extending the test timeout or weakening assertions. All temporary dependency storage, including the post-build outer node_modules move, was restored after validation.
