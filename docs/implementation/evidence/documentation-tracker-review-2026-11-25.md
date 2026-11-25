# Review issue 8: documentation and tracker accuracy

Date: 25 November 2026. Source baseline: Backend `098833f`, Frontend `9e5a7ce`.
Scope: documentation and progress reconciliation. No new product policy,
provider agreement, financial action or launch approval is inferred.

## Findings and corrections

| Drift | Verified source / correction |
| --- | --- |
| C-02 says release/payout adapters do not exist; T-03 still points to discussing issue 6. | Both adapters are registered in `payluk_release.py` / `payluk_payout.py`; review evidence 1–4 and shipping evidence are present. Current next actions identify the actual remaining limits instead. |
| Payluk closeout/checklist call items 3–5 complete and live-verified, while their matrix still has unanswered rows and later safety fixes changed acceptance. | Preserve earlier reported staging journeys as historical observations; distinguish supported implementation, fresh automated checks, exact current provider acceptance and actual bank receipt. Public API documentation is not acceptance of every product/contract requirement. |
| Runtime/setup guidance says no delivery and live keys are rejected. | `payluk_checkout_service.context` accepts one line with a known quoted delivery fee, rejects store-credit and unsupported baskets, and shares the validated test/live configuration. Update instructions to neutral flags/canonical routes and migrate to `head`. |
| Commission receipt reconciliation is described as collection/waiver execution. | `payluk_commissions.py` explicitly never initiates collection. Local waiver accounting does not prove a provider-side fee waiver or company-wallet credit. Keep exact routing/collection acceptance pending. |
| Default financial identity gate is still described as KYC in some current guidance. | Owner-approved bank resolution/confirmation is the Payluk launch gate. Business/CAC is later scope; bank confirmation is not identity/business verification. |
| Sequence guide, frontend README and verified foundations still tell readers to begin already completed modules. | Current entry points reference the generated tracker; chronology and earlier implementation milestones are labelled historical. Correct test commands, server-only API configuration, clean lint/audit baseline and Marts naming. |
| The implemented authentication contract omits the new Google-link cookie/confirmation. | Add the explicit browser-bound password confirmation and link to the scoped Google guide. |

## Evidence discipline

No task is promoted to `verified`, no decision is marked resolved, and no release
gate is passed by this documentation review. Existing evidence IDs, source
revisions, test counts, failures and earlier provider observations remain
historical. A previous report cannot certify a changed adapter. The new review
register links issues 1–8 without renumbering the fixed five Payluk work items.

GitHub branch metadata read during this review reported Backend `development`
and `main`, and Frontend `development`, as unprotected. Organization/repository
ruleset reads returned 403 through the available connection. No branch setting
was changed, and unavailable ruleset details are not treated as evidence that no
organization rule exists. Deployment gates are independently verified; repository
governance still requires administrator confirmation.

The store-logo fix is independently tracked in its recovery guide. The hosted
run and both public image-byte checks subsequently passed (E-R03-019); an
in-progress pipeline, repaired URL or DTO alone was not used as proof of recovery.

## Validation

Validate the source tracker/dashboard and release coverage with the existing
repository generators. Check edited Markdown links and whitespace. These checks
verify documentation consistency; they are not new runtime/provider acceptance.

Source task-state comparison retained all 32 task states: 14 verified, 12
implemented, 3 in progress, 1 blocked and 2 planned. Names and current next actions
were corrected without new verification claims. The generator now explains the
state meanings and displays the actual current action before the dependency
order. The existing 62-scenario/invariant coverage map validates without inferring
new acceptance. Edited local Markdown targets exist and whitespace checks pass.
