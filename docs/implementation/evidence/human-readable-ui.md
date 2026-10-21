# Human-readable UI references

2026-10-21. Product-owner correction: UI must reference entities by meaningful
names and must never require or display their internal database identifiers.

Replaced raw store-ID entry in conversations and Explore with reusable store-name
search/selection. Results show store names and public locations. Added a bounded
public store lookup (literal substring search, maximum 20 active nondeleted
stores; only ID/name/location in the transport). Identifiers remain internal to
payloads, routes, option values and React keys; server authorization is unchanged.

Authorized conversation summaries now return store and customer first names.
Negotiation selections use product name, variant attributes, quantity and unit.
Removed visible message UUID references and controller revision numbers. Product
preferences show the product name. Missing entities use descriptive unavailable
states, never identifier fallbacks. Explore offers a name-based Message store
entry point. No customer directory, account email or phone disclosure was added.

Standing frontend contributor instruction: `Frontend/AGENTS.md`, with detailed
policy in `Frontend/docs/ui-reference-policy.md`. This rule applies to future
modules too. Merchant-defined SKUs and deliberately designed customer order
numbers are separate from raw database identifiers.

Verification:
- Isolated backend suite: 224 passed in 50.14s.
- Frontend type check and production webpack build passed.
- Frontend lint baseline passed, retaining 10 existing errors and one warning.
- Selected changed application Python files pass Ruff F; existing test-file Ruff
  findings remain outside this change.
- Browser result recorded below; tests now select stores by name and assert raw
  store/conversation/product identifiers are absent from visible conversation text.

Source-only local work; no push, deployment or development image rebuild. No
migration or host-port changes. P-01 work remains present and in progress.

Final browser run: **9 passed in 43.0s**. Source hashes are recorded in
[the source snapshot](human-readable-ui-source-snapshot.json).
