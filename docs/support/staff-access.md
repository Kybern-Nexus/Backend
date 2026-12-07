# E-04 staff access and case workspace

On 2026-11-04 the product owner approved invited staff only, mandatory MFA, case assignments, separate case-decision/moderation/reconciliation permissions, no own-case adjudication and no support action itself moving money. This settles the staff-access policy slice of DEC-07; it does not assign SLOs, operational owners, independent security assessment or release approvals.

## Implemented boundary

Staff grants are separate from buyer/merchant roles. An active dedicated AdminUser account must be explicitly invited by a trusted operator. Marketplace access/refresh tokens never grant staff authority. Provisioning, revocation, MFA recovery and case assignment have no public/self-service grant endpoint. Database-backed grants have bounded permissions, versions and immutable audit records. Case reading, deciding and review assessment require an unexpired MFA elevation bound to the current active AdminSession and grant version, plus current case assignment. A case buyer or store owner cannot use staff access on that case.

MFA uses standard SHA-1/30-second/six-digit TOTP with 160-bit random seeds, row-locked replay counters, a one-step clock tolerance, persisted five-attempt lockout and a default 15-minute elevation (configurable 60–3600 seconds). Fresh login within five minutes is required for initial enrollment. Logout, session expiry, revocation, MFA reset or loss of assignment closes the corresponding access. Reset requires separately verified operator recovery; email/password-reset flows do not remove staff MFA. The API commits incorrect-code counters before returning an error.

A dedicated rotating AES-GCM keyring (`SUPPORT_MFA_ENCRYPTION_KEYS`, `SUPPORT_MFA_ACTIVE_KEY_ID`) encrypts seeds with staff/version binding. Missing keys fail closed for MFA enrollment/verification without preventing ordinary application startup. Keep old key versions during rotation. Never reuse conversation keys. Compose maps the optional settings on the API only; user-selected ports are unchanged.

`/support` has a dedicated staff sign-in gate and queries the actual admin session and staff boundary; it no longer requires a buyer/merchant login. Its isolated client uses admin CSRF and never attempts marketplace-token refresh. It offers authenticator enrollment/verification, assigned cases, private case detail, paginated discussion and protected photo download. Keys are transient component state, cleared on success, timeout and account change; they are never placed in URLs, browser storage or telemetry. There is no third-party QR-generation request. Decision and review-assessment forms now require per-item outcomes, rationale and version-bound confirmation, with immutable-command retry after uncertain responses. Failed refreshes retain retry controls while disabling new actions. The screen extends the inspected approved merchant-case card/notice patterns and existing semantic theme tokens; no dedicated approved staff mock is claimed.

## Local configuration

After applying migrations, generate a dedicated 32-byte key locally with
`openssl rand -base64 32`. Put the result in your ignored `.env.compose` as
`MP_SUPPORT_MFA_ENCRYPTION_KEYS='{"v1":"YOUR_GENERATED_BASE64_KEY"}'` and set
`MP_SUPPORT_MFA_ACTIVE_KEY_ID=v1`. Recreate the API service to load it. A direct
API run uses `SUPPORT_MFA_ENCRYPTION_KEYS` and `SUPPORT_MFA_ACTIVE_KEY_ID` instead.
The optional TTL defaults to 900 seconds. Never commit the generated key or use
the synthetic verification key for a real environment. Without this configuration,
ordinary application use works while staff enrollment fails closed.

## APIs

- `GET /api/v1/support/access`: own invitation/permission/MFA status; never a seed.
- `POST /api/v1/support/mfa/enroll`: invited-account, recent-login setup; private/no-store response containing the temporary seed/standard authenticator URI.
- `POST /api/v1/support/mfa/verify`: CSRF-protected verification and persisted abuse controls.
- `GET /api/v1/support/cases?page=1`: only currently assigned, non-own cases; 20 rows/page and whole assigned count. Public case references and names are rendered, not database IDs.
- `GET /api/v1/support/cases/{case}?page=1`: guarded detail and discussion pages.
- `GET /api/v1/support/cases/{case}/evidence/{photo}`: same assignment/MFA checks, audited read, private attachment, nosniff and restrictive CSP.
- `POST /api/v1/support/cases/{case}/decisions` and `/reviews/{review}`: separate exact permissions through the existing versioned human-decision service; rechecked before/after the order lock. These record decisions/review assessments, not refunds or transfers.

Case access and changes commit their audit before returning private content or a success. Browser cookies and the existing CSRF/origin checks protect writes. Assignment queries and case reads enforce ownership conflicts independently. The legacy `/commerce/support/*` seams remain default-denied; the new workspace passes explicit session-bound authority rather than trusting a client-supplied staff flag.

## Trusted operator usage

Run inside the backend environment with its configured database, after migrations and keyring configuration. The operator reference must identify the accountable operator/change record. Do not put seeds, OTPs or banking details into it. This command is an administrative database capability; do not expose it through a public request or grant ordinary support staff its infrastructure credentials.

```sh
.venv/bin/python scripts/support_staff.py invite --email staff@example.com --permission cases.read --permission cases.decide --permission cases.review --operator-ref approved-change-reference
.venv/bin/python scripts/support_staff.py assign --email staff@example.com --case-reference PUBLIC-CASE-REFERENCE --operator-ref approved-assignment-reference
.venv/bin/python scripts/support_staff.py unassign --email staff@example.com --case-reference PUBLIC-CASE-REFERENCE --operator-ref approved-reassignment-reference
.venv/bin/python scripts/support_staff.py reset-mfa --email staff@example.com --operator-ref independently-verified-recovery-reference
.venv/bin/python scripts/support_staff.py revoke --email staff@example.com --operator-ref approved-revocation-reference
```

These examples do not create real staff, send invitations or configure production keys. Initial invitation delivery is manual through the established operator process until E-05 delivery is accepted. Reinviting an existing/revoked record is deliberately rejected rather than silently restoring authority. Staff audit and grant records block destructive populated migration rollback; normal account soft deletion does not remove their history.

## Completion and activation boundary

All provider-independent E-04 controls are implemented: staff access, assigned case decisions/reviews and return revisions, moderation, financial reconciliation review, operator search/reassignment/recovery and synthetic runbook exercises. See [runbooks](runbooks.md) and [completion evidence](../implementation/evidence/e-04-completion.md). The task remains implemented rather than production-verified: actual owners, SLO/recovery targets, staff training and independent assessment under DEC-07 remain external release acceptance. Live financial/carrier finality and external notifications retain their separate gates.

The operator CLI is the administrative interface for this release. `permissions` replaces a permission set and invalidates prior MFA state; `reinvite` explicitly reauthorizes a revoked grant. Work is imported with `sync`, found with `queue` and assigned by public work reference. Staff cannot grant themselves authority.

## Decision/review controls — 2026-11-05

Support detail now supplies an opaque `case_version` even before the first human decision. Confirmation pins this value; newer activity clears the effective confirmation and requires review/reconfirmation. Each submission freezes its command identity, version, scope and rationale. An uncertain response retains exactly that command for retry, including while a fresh case read is unavailable. Known rejection refreshes case state and requires confirmation again. A successful write is acknowledged separately from readback and from any refund/release. Assigned-case navigation/pagination cannot silently discard a pending command.

First decisions and review assessments have separate permission checks. Accepted-review revisions use the existing guarded decision endpoint and explicit return-handling options; fresh return issues use canonical return-history eligibility, separate staff evidence snapshots and immutable command receipts. These controls do not claim that staff reviewed evidence they never chose to inspect; they record the actor, submitted rationale and explicit acknowledgement while the server independently validates authority and current case facts.

## Moderation and financial review

`GET /api/v1/support/work` and its detail route return only assigned work permitted by the current MFA-bound grant. Moderation photos have separately guarded private download routes. Moderation actions preserve immutable originals, require a permitted ground for hide/restore and support audit-only no-violation decisions. Low ratings, reports and disputes do not automatically hide feedback. Financial actions acknowledge/request existing evidence/record matched evidence/keep review held. They never clear a financial hold, move balances or certify a bank result. Exact procedures and ownership conflicts are covered in the runbooks.
