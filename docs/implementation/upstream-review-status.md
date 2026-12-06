# Development review: current disposition

Shipping row updated 6 December 2026; other rows retain their dated evidence. This is the review of the incoming development changes,
not a new product roadmap. Task status and launch decisions remain in the
[generated dashboard](status.md) and [source register](tracking/work-items.json).

| Issue | Finding | Current disposition | Evidence / remaining action |
| --- | --- | --- | --- |
| 1 | Payout recovery could create or execute another withdrawal | Fixed and tested; recovery reads status only. | [Recovery review](evidence/payluk-payout-recovery-review-2026-11-24.md). |
| 2 | Release/payout completion trusted insufficient financial evidence | Fixed for the supported full-standard-escrow scope; partial release remains unsupported. | [Financial evidence review](evidence/payluk-financial-evidence-review-2026-11-24.md). Actual provider/bank acceptance is separate. |
| 3 | Seller withdrawal assumed a zero fee | Fixed: actual intent quote, exact consent, gross reservation and canonical execution outcome. | [Fee review](evidence/payluk-payout-fees-review-2026-11-24.md). |
| 4 | Bank resolution was represented as financial identity verification | Owner-approved bank-only launch policy implemented and tested; no identity/CAC claim. | [Policy review](evidence/payluk-bank-policy-review-2026-11-24.md). |
| 5 | Automatic-shipping category request/response mismatch | Fixed in the owner's incoming commit; checked against current source. | [Category review](evidence/shipping-category-upstream-review-2026-11-24.md). |
| 6 | Shipping used placeholder packing/contact data | Explicit merchant packing defaults and mass/category checks fixed and locally verified. Provider-origin signed sandbox intake now passed; physical/live and deployed known-order lifecycle acceptance remain. | [Packing fix](evidence/packing-defaults-2026-12-06.md), [actual signed intake](evidence/shipbubble-signed-intake-2026-12-06.md). No signature bypass or automatic release. |
| 7 | Deployments could bypass verification/security checks | Gated backend/frontend pipelines passed and deployed. Google explicit-linking policy is implemented. | [Hosted gates and regressions](evidence/devsecops-and-google-linking-2026-11-25.md). Cloudflare session and [logo-reference](../security/store-logo-references-2026-11-25.md) regressions are fixed and deployed; both affected logo images passed actual byte checks. Branch protection remains an administrative follow-up. |
| 8 | Completion claims, setup guidance and tracker disagree | Current guidance reconciled against scoped implementation/evidence; historical observations retained as dated history. | [Documentation review](evidence/documentation-tracker-review-2026-11-25.md). This does not accept unresolved provider contracts or upgrade release gates. |

The older automatic-Google-linking finding was handled alongside issue 7 under
the owner's explicit password-confirmation decision. Actual Google consent and
review of identities linked under the previous policy remain launch checks.

Current financial detail: [fixed five-item Payluk checklist](../commerce/payluk-completion-checklist.md),
[provider matrix](../commerce/payluk-provider-acceptance-matrix.md),
[runtime configuration](../commerce/payluk-runtime-configuration.md).
Current delivery detail: Shipbubble-arranged MartsPlaza delivery and store pickup;
merchant delivery is deferred. Configured nationwide coverage does not certify
every route, a physical delivery, or escrow-release authority.
