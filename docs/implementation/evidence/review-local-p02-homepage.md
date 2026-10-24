# Review of local P-02 completion and homepage wiring

2026-10-23. Reviewed Backend `ef74ca4` and Frontend `5eb062f` after fast-forward
pulls. Both original worktrees were clean. Custom Compose host ports are retained.

The local P-02 completion note records three synthetic live smoke cases and an
outage/fallback observation, plus local isolated tests. It is local-reported
verification, not a claim that the cloud repeated live AI calls or that all 19
eligible language cases passed. Retain the P-02 orchestration checkpoint; broader
language relevance, FAQ/preferences, invoice reconciliation and final retention
policy still need their stated follow-up before production activation.

Corrections to the homepage/conversation integration:

- Removed arbitrary “Mart”/“Store” fallback when starting a product offer. A store,
  product, variant and unit must all be explicitly selected. Failed negotiation
  creation stops before posting a message; retries preserve the submitted message.
- Product cards use public managed images (or a clear missing-image state), server
  quotes and actual minimum quantities. Fixed-price/unavailable selections cannot
  submit negotiable offers. Removed hardcoded demo-store attribution, sample-store
  links, fake product photos, blanket PricePal availability claims and the public
  development test banner. Published stores are derived from the actual feed.
- Corrected deep-link selection so switching conversations does not jump back to
  the initial URL's conversation. Deduplicated automatic store opening and kept
  product/variant/unit controls consistent with their effective selection.
- Restored explicit seller approval confirmation removed by the UI rewrite;
  preserved the max safe money bound, explicit summary acceptance and waiting
  consent. Removed private-minimum terminology from the buyer's waiting prompt.
- Restored accessible names for chat messages, negotiation selection, refresh and
  deal review. Browser tests follow the new chat/offers tabs and product picker.
- Removed one reviewed obsolete lint allowance after fixing derived form state;
  no new lint allowances were added.

Validation results are recorded in the accompanying C-01 foundation checkpoint.
No private environment files or credentials form part of these changes.
