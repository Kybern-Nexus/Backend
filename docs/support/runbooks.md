# Support operator runbooks

These procedures are exercised with synthetic cases by E-04 verification. Actual staffing, on-call ownership, SLOs and independent security/release approval remain DEC-07; no test assigns those duties to a real person.

## Provision, assign and revoke

A trusted infrastructure operator verifies the staff identity independently, obtains the approved least-privilege permission list and records an operator/change reference. Use `scripts/support_staff.py invite --email ... --permission cases.read --permission cases.decide --permission cases.review --operator-ref ...`. Ordinary buyers/merchants cannot call a grant API. The invite command creates a dedicated admin account if needed and prompts for an initial password without echo. Staff open `/support`, sign in with that staff password, enroll their authenticator after fresh login and verify the current admin session. Ordinary marketplace login is separate; deploy the coordinated Frontend staff gate. Keep MFA keyring versions separately secured; never place seeds or codes in tickets or screenshots.

Use `cases --query <public case reference/store/customer name> --operator-ref ...` to locate disputes, then `assign --email ... --case-reference ... --operator-ref ...`. Own purchases/store cases are rejected. Staff inspect the assigned item quantities, complete discussion/evidence, deadlines and current decision before acting. New activity requires refreshed confirmation. After an uncertain write, retry the same frozen action; do not invent a replacement instruction. The server checks authority again even on replay.

`unassign` removes a case immediately. `permissions` requires an explicit replacement permission list and invalidates all prior MFA elevations, requiring fresh enrollment. For lost factors, independently verify the employee first, then `reset-mfa`; no email/password recovery bypasses staff MFA. `revoke` closes staff access. `reinvite` is an explicit audited reauthorization, not an automatic login side effect. Inspect `audit --email ... --operator-ref ...` for bounded actor/event history.

## Moderation

Run `sync --operator-ref ...`, then `queue --operator-ref ...` to obtain named/public-reference moderation and finance work. Use `assign-work --email ... --work-reference SW-... --operator-ref ...` (or `unassign-work`). Only MFA-verified staff with the corresponding permission and current assignment may open the work item. Staff cannot moderate their own store/purchase feedback.

Reports, disputes and low ratings never hide content automatically. Inspect the original and relevant comments/photos, including protected hidden-photo downloads. For honest criticism without a permitted violation, record **no violation**, preserving visibility. Hiding/restoring requires a specific permitted ground: exposed personal information, spam, threats or abuse. Select the original or exact named comment, confirm the current evidence, and record the action. Originals remain immutable. Restore mistaken hiding through another audited action; never edit the customer's review. Reassignment and action history remain attributable.

## Financial review

The finance permission and assignment are separate from moderation/case decisions. Inspect the original operation reference, provider, case reason, existing hold and recorded response/conflict/statement evidence. Acknowledge the review, record a provider-evidence request, link only an existing matched evidence record, or keep the **review** held. These actions never clear financial holds, change balances, submit/retry a transfer, certify a refund or assert bank finality. Partner contact is a separate operational step until accepted external notification integration exists.

Do not accept screenshots, manually entered bank results or staff statements as verified custody/settlement evidence. Signed provider recovery, final bank credits/no-credit facts, refund gap funding and live delivery proof remain T-03/T-05/provider acceptance gates. Preserve the original operation and reconcile through those guarded contracts when the partner supplies verified facts. Never create a second transfer to resolve an uncertain one.

## Return-related case review

After accepted decision reviews, staff may record a superseding per-item decision with rationale. Fresh physical-return issues additionally require a new support request and explicit handling: accept actual received-return evidence, waive return only with a refund-without-return outcome, or replace arrangements. The server derives availability from canonical return history. Staff evidence snapshots include return events while the underlying return-proposal version remains unchanged by its own proposal. Conflicts refresh and require reconfirmation. None of these decisions proves stock condition, bank credit or completed delivery.

## Incident response and handover

For suspected staff compromise, revoke the staff grant and affected dedicated admin sessions through the staff operator process; preserve immutable staff/case/moderation/finance evidence. Reassign affected work to a separately authorized operator. For disputed payment facts, keep holds and the original provider references, collect authenticated provider evidence and escalate to the named financial owner when assigned. Do not bypass a denied permission, MFA check, private-media policy or partner verifier to unblock a queue.

Before real support activation, the product/operations/security owner must name actual responders, confirm recovery/SLO/retention targets, approve staff training and have the privileged surface independently assessed. Local runbook success is implementation evidence, not production staffing or financial-provider approval.
