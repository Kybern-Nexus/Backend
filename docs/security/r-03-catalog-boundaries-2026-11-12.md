# R-03 catalog privacy and authorization — 2026-11-12

Scope: public catalog/store/homepage/SEO responses, private merchant catalog
reads and product writes, and search projection/response authority. This is an
engineering review and regression suite, not independent assessment or a review
of every application privacy boundary.

## R03-S06 — private resource existence revealed before ownership

The private product/variant lookup loaded a resource by its supplied UUID before
checking store ownership. Consequently a buyer or another merchant could receive
different denial status/messages for an existing resource and a missing UUID.
This could disclose existence of unpublished inventory; it did not demonstrate
access to prices, stock, credentials or write authority.

Product lookup now resolves the authenticated merchant's store before selecting
the requested product with both resource and store predicates in SQL. Variant
lookup first joins its product and restricts that product to the owned store,
then retains the existing product-before-variant write-lock sequence. Owner
reads/writes, draft visibility to owners, suspended-store policy and stock/version
checks retain their existing semantics. Valid foreign and missing UUIDs now
produce the same denial status/body within the checked routes. Constant-time
responses and every possible route are outside this claim.

## Executable acceptance

`verification/test_public_catalog_security.py` uses the mounted application,
real middleware, real PostgreSQL, persisted sessions and actual signed access
cookies. It does not replace authentication/role dependencies with fake users.
Its database dependency points to the existing isolated `backend_verify`
factory. This check does not start the application lifespan or certify a deployed
network/CDN. Owned synthetic users, sessions, stores and products are cleaned up.

| Boundary | Checked behavior |
| --- | --- |
| Private product, catalog listing and stock-history reads | Anonymous requests denied; buyers denied; another merchant cannot read the target resources and sees only an empty own-store listing. Owner product read succeeds, including its private floor, with private/no-store headers and Cookie/Origin variation. |
| Public product, store-scoped listing, homepage, store identity and both SEO inventories | Anonymous, owner and buyer requests omit private floor values/keys, stock positions, account fields and credential canaries. Authenticated responses are private/no-store. Public variant minimum quantities remain legitimate public selling terms. |
| Private resource lookup | Valid foreign draft-product/variant references and missing UUIDs have equal denial status/body for a real buyer and another merchant with their own store. |
| Product mutation | Another merchant and a buyer, each with a valid session and genuine CSRF token, cannot change the target floor; its private floor and version remain unchanged. |
| Search index projection | Actual PostgreSQL-backed public projection omits private fields and canaries. |
| Poisoned search result | A controlled adapter returns a correct public ID/revision plus a fake price, private floor and owner email. The API rehydrates from PostgreSQL, returns the authoritative public asking price and drops injected private fields. This is not live Elasticsearch transport acceptance. |

The canaries are synthetic: a private floor and owner email plus actual test
session tokens, never production data. The assertions inspect nested response
keys and values; failures must not be waived by removing canaries or weakening
the principal/ownership checks.

The regression was also exercised against the original lookup functions loaded
only in an isolated verification process. Both buyer and foreign-merchant
existence checks failed with the old implementation; no application source was
rewritten during that comparison. The fixed implementation passes.

## Reproduction and remaining scope

Run sequentially with the isolated integration/broker harness. The normal full
verification runner includes this module. A focused run should include catalog,
browser-session and search/media checks as well; all require explicit isolated
integration settings. Never reuse a production cookie or database.

Review remains open for conversation/model context, bank/financial/support
responses, telemetry/log/export paths, SSR/cache/CDN behavior, actual provider
traffic and the broader control/test map. Existing earlier tests cover parts of
these areas but are not newly certified here. Independent assessment and
R-01/DEC-07 acceptance remain open. No migration or frontend change is needed.

## Recorded validation

- Full backend/broker regression: **1,376 passed in 444.50s**.
- Final focused catalog/privacy/session/search-media checks, including the
  explicit unpublished-resource regression: **61 passed in 6.89s**.
- Before-fix comparison of those draft-resource checks: **two expected call
  failures**, with no setup/teardown errors, in 1.67s; the proof process
  asserted these outcomes and exited successfully. Application files were not
  modified for the comparison.
- Real-API merchant inventory browser journey: **1 passed in 28.7s**, exercising
  store/product creation, exact bulk stock, private-floor protection and retries.
  Frontend revision `2ef0ee6`; no frontend source changes in this slice.
- New test Ruff/format, source hashes, tracker, release-coverage and whitespace
  checks passed. The adjacent source snapshot pins the service and final tests.
