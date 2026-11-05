# E-04 provider-independent completion — 2026-11-05

This report supersedes the local unfinished-work lists in E-E04-001 and E-E04-002. The tested source is identified by the adjacent SHA-256 snapshot (Backend base ef9cd0b, Frontend base b92bbdd plus cumulative E-04). Implementation is distinct from production activation.

## Completed scope

Invited, verified accounts receive separate least-privilege staff grants. Session-bound mandatory TOTP uses encrypted seeds, replay protection, persisted lockout, short elevations and versioned revocation. No public endpoint grants staff access. Trusted operator commands cover invitation, explicit reauthorization, permission replacement, factor recovery, revocation, named case search, assignment/reassignment and bounded audit inspection. Synthetic CLI exercises validate the actual runbook commands.

Assigned cases expose paginated discussions and protected evidence. Per-item decisions, review assessments and fresh return-related revisions require explicit rationale and confirmation against current evidence. Staff context versions include return activity without invalidating the underlying return proposal with its own event. Immutable command receipts preserve the original domain version for identical retries after uncertain responses. Permissions, ownership conflicts, session/MFA and assignment are rechecked under the relevant locks. Buyer/store-owner staff cannot adjudicate their own cases.

Reported reviews and financial cases become separately assigned work. Moderation can preserve honest negative feedback with an audited no-violation action, or hide/restore specific originals/comments only for approved grounds. Originals remain immutable; photos require the same privileged access. Financial review uses existing matched response/conflict/statement facts and can acknowledge, request evidence, record existing evidence or keep the review held. It cannot release financial holds, alter balances, retry transfers or manufacture bank finality. Own-store and own-purchase conflicts also apply to payout allocations.

The UI uses approved case/card/form/theme patterns with named entities, accessible labels and responsive controls. A dedicated approved staff mock does not exist; the extension is documented in Frontend's approved UI reference. Pending commands remain unchanged through response loss/read outages. Navigation cannot discard them silently; changed evidence requires fresh confirmation.

## Validation

- Full isolated backend integration suite and local RabbitMQ verification: **1,090 passed in 399.44s**; no skipped tests.
- Focused staff, moderation, reconciliation, human-review and return checks: **54 passed in 33.01s**.
- Production Next.js webpack/TypeScript build: passed.
- Disposable PostgreSQL migration upgrade, empty rollback and re-upgrade through **e04d20261105d**: passed. Populated privileged history remains protected against destructive rollback.
- Final complete production-browser suite: **33 passed (7.6m)**. Actual staff MFA/enrollment/revocation, case decisions/reviews, response-loss retries, protected moderation photos, honest-feedback preservation, spam hide/restore and financial review with unchanged balances passed alongside existing buyer/merchant journeys.

Reproducible entry points:

```sh
.venv/bin/python scripts/run_local_broker_verification.py
.venv/bin/python -B scripts/verify_return_migration.py
NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --max-failures=1
```

Use the isolated environment and existing verification runner setup described by the scripts; never direct synthetic fixtures at production. Logs are `/workspace/scratch/e04-complete-full.log`, `e04-focus-final.log`, `e04-complete-build.log`, `e04-complete-migration.log` and `e04-complete-browser.log`. The full run used the isolated PostgreSQL/Redis/Elasticsearch environment and real local RabbitMQ. All people, accounts, grants, authenticator keys, payments and provider facts were synthetic; there were no external invitations, messages or transfers.

Earlier browser attempts exposed a test selection missing its handover/payout prerequisites, then Elasticsearch refusing shard allocation at its disk watermark. The final run uses the complete ordered suite, including shared merchant/buyer sessions and handover/payout setup journeys. An isolation assertion now uses an active unrelated account because the earlier security journey deliberately suspends the original buyer; the rejection/visibility assertion is unchanged. Feed-like checks explicitly scroll the lazy-loaded card into view before interaction and again after reload, while retaining persistence and public-count assertions. Installed tooling was temporarily moved to RAM for disk headroom, with no service data deleted and no disk safeguards weakened. No product assertions were removed to accommodate failures.

## Remaining activation gates

E-04's provider-independent implementation is complete; production verification remains gated. DEC-07 still needs actual operational owners, SLO/recovery/retention targets, staff training and independent security/release signoff. Signed financial recovery/finality and live delivery evidence remain the deferred T-03/T-05/provider contracts, and external notification delivery remains E-05. Refund gap funding and manual bank-certification seams remain denied. Staff review never substitutes for authenticated provider evidence. See [operator runbooks](../../support/runbooks.md).
