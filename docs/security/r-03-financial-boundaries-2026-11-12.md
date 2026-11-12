# R-03 refund-bank and support-case privacy — 2026-11-12

Scope: order refund/dispute reads, bank-response minimization, and invited staff
case access with MFA/assignment. This is engineering acceptance against isolated
local services, not independent assessment, real bank verification, custody,
withdrawal or financial-provider certification.

## R03-S08 — support case denial-body existence signal

The generic human-case guard and the staff invitation/MFA/assignment guard used
different 403 messages. An unrelated signed-in account, or an invited/MFA-verified
staff member without the case assignment, could distinguish an existing case
from a missing UUID by the denial body. No unauthorized bank or dispute-content
access was demonstrated.

The human-case denial now uses the same message as the verified staff-access
guard. Status, invitation, role conflict, permissions, session MFA and assignment
checks remain unchanged. Existing/missing valid UUIDs produce equal denials in
the reviewed account/staff paths. Constant-time responses are not claimed.

## Executable acceptance

`verification/test_financial_security.py` uses real persisted sessions and signed
cookies with the mounted application and its middleware. Authentication is not
overridden. The database dependency uses the existing isolated `backend_verify`
fixture factory. Staff setup uses the actual invitation/enrollment/TOTP services
and a distinct verified session; no fake staff-authority object is injected.
The test does not start the application lifespan or validate a deployed cache.

The refund fixture creates a synthetic paid-order/dispute/resolution and a
confirmed refund-bank record. A controlled bank adapter returns unique private
account-name/beneficiary canaries. Internal synthetic quote preparation reserves
refund funding; no money-movement adapter is called. Existing helpers clean the
owned financial scenario; added sessions/users and temporary MFA configuration
are also removed/restored.

| Boundary | Checked behavior |
| --- | --- |
| Buyer refund read | Positive response includes nonempty operations and the buyer's own resolved account name plus last four digits. It omits the full account number, provider beneficiary token, merchant commission/funding-basis reversal fields and operation fee fields. |
| Merchant refund read | Positive response has no buyer bank object or bank-verification capability. The account name, number and beneficiary canaries are absent. |
| Unrelated account | Refund/dispute reads return 404 without bank or complaint canaries. |
| Ordinary buyer/merchant versus support | Owning an order or store does not grant staff access. Buyer, merchant and unrelated account support reads return 403; existing/missing case denials match. |
| Staff without assignment | A real invited, MFA-elevated user is still denied; existing/missing denials match. |
| Assigned staff | After explicit assignment, the same session reads actual complaint content with private/no-store and Cookie/Origin variation, while bank-name/number/token canaries remain absent. |
| Missing MFA proof | Removing that session's elevation causes a 403 again, with no complaint or bank content. Existing timed expiry/revocation tests remain in the focused regression. |

An isolated comparison loads the original human-case guard only into a test
process. The unrelated-account and unassigned-staff denial-equality checks fail;
buyer/seller role controls pass. The proof asserts these exact outcomes without
source rewrites or fixture errors. The fixed implementation passes all checks.

The existing payout code review retains its explicit browser DTO allowlist and
keeps beneficiary submission context internal. Existing payout regressions are
included in the focused run. This slice does not claim a newly executed real-bank
withdrawal, a comprehensive payout transport audit or permission to expose bank
identifiers to customer/support browsers.

## Remaining review

Review telemetry/logs/export, SSR/cache/CDN, other financial/webhook/provider
payloads and CI/action/secret/image/lifecycle controls. Independent assessment,
production access/operations and R-01/DEC-07 acceptance remain open. External
financial onboarding remains deferred. This slice needs no migration, frontend
source or service configuration change.

## Recorded validation

- Full backend/broker regression: **1,390 passed in 418.52s**.
- Final financial/refund/payout/support checks: **89 passed in 46.46s**.
- Original-guard comparison: **two expected denial-equality failures and two
  passing role controls in 3.95s**, no fixture errors or source rewrite. The proof
  asserted these outcomes and exited successfully.
- Real-API invited-support enrollment/session-MFA/revocation browser journey:
  **1 passed in 24.5s**, unchanged Frontend `2ef0ee6`.
- New-test Ruff/format, exact source hashes, tracker/coverage and whitespace
  checks passed. The adjacent snapshot pins reviewed data projections, guards
  and final test code.
