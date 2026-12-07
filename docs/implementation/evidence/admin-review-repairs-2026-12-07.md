# Admin review repairs — 7 December 2026

Scope: remaining findings from Backend e03b9b2 / admin a2cd46d review,
reconciled with the later dedicated admin identity changes in Backend 9f5cf08
and admin 755842f. Owner's
later Compose port/service changes and admin Docker/Nginx proxy were pulled and
retained. Admin styling retains the shell, responsive navigation and semantic
theme; operating panels now consume real APIs instead of prototype records.

| Finding | Implementation | Local validation |
| --- | --- | --- |
| 1 API import | Fixed and pushed in d3e3347 history | Passed |
| 2 migration heads | Fixed and pushed in d3e3347 history | Passed |
| 3 staff identity / role | Server identity and granular permissions; no seeded-account assignment; revocation/MFA expiry closes workspace | Desktop/mobile browser checks passed |
| 4 demo authority / data | Prototype login, MFA shortcut, data and local actions removed from runtime; explicit loading/empty/error states | Build, permission tests and outage checks passed |
| 5 manual financial hold removal | Staff cannot clear provider-evidence holds, including via annotated database updates; buyer/store/payout conflicts excluded | PostgreSQL and cookie/MFA HTTP checks passed |
| 6 invalid ORM fields | Signed ledger amount and exact snapshot totals replace nonexistent columns | Real-schema HTTP reads and populated order test passed |
| 7 assigned-only case reads | Ordinary case readers see assigned cases only; personal cases excluded; triage is separate, reads audited; moderation/finance scopes retained | Assignment/revocation HTTP test passed |
| 8 logout | Server logout and cookie revocation; failure remains visible; no local-success claim | Server-session and desktop/mobile browser checks passed |
| 9 restore request | Required client ID supplied; failed actions stay open; publication validation retained | Desktop/mobile restore browser checks passed |
| 10 recovery audit / retries | Durable operator command, reason, scoped idempotency, revision, lease checks, deadline cancellation and monotonic attempt history | Release and payout recovery HTTP/idempotency/audit/bounded-lookup checks passed; release/payout regression passed |

## Financial boundaries

Closing a nonfinancial review is an annotation, not proof of provider payment.
Provider-evidence holds remain held and require provider reconciliation/escalation;
this change deliberately provides no manual unhold or declare-paid bypass.
Release recovery only permits a lookup of an already-submitted operation, with no
financial hold, and cannot create a new payment. Its database exception requires
the corresponding immutable audited command. Each new audited payout recovery
command adds one canonical lookup to the bounded budget; HTTP retries of the same
command add nothing. Attempt counters never reset. Provider operations remain
under the existing domain fences and canonical response verification.

## Deployment / evidence boundary

Backend migrations through a01r20261207 precede rollout of updated admin finance
controls. No provider writes, EC2 deployment or production acceptance performed
from this workspace. The browser checks use synthetic HTTP; PostgreSQL tests use
backend_verify, actual cookie/MFA/CSRF handlers and rolled-back isolated fixtures.
Full end-to-end acceptance against the deployed admin remains separate.

Unsupported prototype-only features (business badges, direct waiver approval,
category editing, announcements and phone updates) have no active fake buttons.
Dispute decisions and evidence/moderation remain in the assigned support workspace.
The README and staff guide describe the actual supported scope.

## Dedicated admin identity follow-up

- Preserved separate AdminUser/AdminSession authentication. Role names remain labels;
  only explicit grants authorize actions. The login route uses the existing Redis
  IP/account rate limiter, preserves password whitespace and rejects malformed
  legacy hashes with a generic 401. Expired admin cookies can use the preauth CSRF
  challenge for login only; privileged mutations still fail closed. Logout revokes
  the server session, and failed logout remains visible in both staff interfaces.
- Existing staff grant UUIDs and historical audit actors are preserved through the
  identity split. Previous elevated browser sessions become revoked tombstones;
  no bearer credential is migrated. Separate staff_actor_id columns distinguish
  native admin decisions from buyer/seller review requests without rewriting
  immutable history or encrypted reason bindings. Email/UUID collisions stop the
  migration for explicit operator review rather than silently merging identities.
- Optional marketplace identity links exist solely for personal-case exclusions.
  Native admin grants, account state, assignments and sessions govern access.
  Matching marketplace registrations created after staff provisioning are linked
  restrictively during authentication too, and personal-store denial is tested.
  Bank/financial authority still comes only from guarded provider verification.
- The original Frontend /support workspace now has native staff sign-in, isolated
  admin CSRF/transport, server logout and safe proxy forwarding of admin cookies.
  It no longer depends on marketplace login or marketplace refresh. The admin
  workspace renders MFA QR codes locally and uses the same admin auth contract.
- Fixed a missing CheckoutOrder import in Payluk checkout's expired/paid error
  classification, found by undefined-name validation during this review.

## Final local verification

- 64 backend checks passed: native cookie/MFA/CSRF boundaries, expired-cookie login,
  whitespace passwords, malformed hashes, rate-limiter response, audited recovery,
  browser sessions, release orchestration, payout dispatch/execution and startup/head.
- 16 support/finance regression checks passed: invitation, MFA replay/lockout,
  expiry/revocation, assignment, actual native-session HTTP decisions, private reads,
  moderation and held financial evidence. Native test fixtures replace obsolete
  marketplace-session assumptions without bypassing the actual API handlers.
- One isolated populated migration regression passed: upgrade from a01m with an
  existing staff grant/elevation to head, preserve identity/elevation references,
  retire browser authority, and repeat upgrade head. Fresh schema migration to
  a01r also passed. Tests use backend_verify/private schemas, never application data.
- Final focused run passed 15 tests (eight boundaries repeated plus seven Payluk
  checkout checks), followed by nine boundary checks including later marketplace
  registration/personal-store exclusion. There are 89 distinct backend checks
  across these runs.
- All 2,786 tests in the authoritative verification directory collect successfully.
  This is collection only, not a full-suite execution claim. A broad root discovery
  also encountered the pre-existing retired api/v1/tests/stores import path; that
  obsolete suite is outside the CI verification target and was not reactivated.
- 12 admin Chromium desktop/mobile checks passed, plus three permission unit checks,
  TypeScript/production build and npm audit (zero known vulnerabilities).
- 16 Frontend review Chromium desktop/mobile checks passed, including the new staff
  login/password/CSRF and failed/successful logout flow. TypeScript, focused ESLint
  and Next production build passed. Browser provider HTTP is synthetic.
- Backend configured static security checks passed. Tracker and whitespace checks
  must accompany the final source register regeneration.

These are implementation/local acceptance results, not deployed or live-money
acceptance. Deploy Backend migrations, admin and Frontend together; verify named
staff onboarding and assigned-case work on the hosted applications. No provider
writes, EC2 deployment or production acceptance occurred in this review. This repair batch is committed for coordinated publication; hosted rollout and
acceptance remain pending.
