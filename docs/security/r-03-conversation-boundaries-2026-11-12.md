# R-03 conversation and Marts context boundaries — 2026-11-12

Scope: signed account-session access to store conversations, offers, facts and
seller reviews; encrypted message storage; and the prepared Marts input. This is
an engineering assessment, not an independent security assessment or review of
live model-provider traffic. Guest claim/fencing and other domains retain their
existing evidence and acceptance requirements.

## R03-S07 — private child-record denial messages

Conversation access already denied nonparticipants without disclosing messages.
Some child-record paths used different missing-resource labels before and after
that check. A foreign negotiation, offer, fact or review could therefore produce
a different 404 body from a missing UUID. The finding concerns resource existence
signals; the review did not demonstrate unauthorized access to private messages,
prices or write authority.

The internal conversation/negotiation guards now accept a server-selected
missing-resource label. Offer-history, offer-summary, fact-confirmation and
review-decision/withdrawal callers retain the appropriate label when parent
access is denied. These labels are constants in trusted code, not request input.
Foreign and absent valid UUIDs return equal denial status/body in the checked
paths. No authorization, decryption, transaction, epoch, provider or stock rule
is relaxed, and read-only offer history retains its existing closed-store
behavior. This does not claim constant-time responses.

## Executable scope

`verification/test_conversation_security.py` creates persisted signed account
sessions and exercises the mounted application middleware/routes without
replacing authentication dependencies. It uses synthetic users and loopback
`backend_verify`. It does not start the application lifespan or certify a proxy,
CDN or provider. The fixture removes its owned sessions, additional users/store
and conversation; the existing chat fixture cleans the original relationship.

| Boundary | Acceptance |
| --- | --- |
| Store thread | Buyer and seller can read their selected thread with private/no-store and Cookie/Origin variation. The same buyer has a second real store relationship; each response includes its own canary and omits the other store's canary. |
| Model projection | Real context preparation contains the current store's message, excludes the other store's message, internal reference values and private pricing keys. The prepared input remains a separate object from internal authority/fencing references. No live model is called. |
| Storage | The raw encrypted JSON message envelope omits the plaintext canary; existing cryptographic binding/tamper tests remain in the regression. This is authorized-assistant encryption at rest, not a claim of end-to-end encryption excluding the assistant. |
| Nonparticipants | A separate buyer and another merchant with their own store cannot read the target conversation, facts or offer history. Known foreign and absent references have matching denials. |
| Private commands | With real session/CSRF proof, both nonparticipants cannot prepare a foreign offer summary, confirm a fact, decide a review or withdraw it. Denials are consistent for foreign/missing references; review state and confirmed source speaker remain unchanged. |
| Store assistant scope | Pairing a conversation/negotiation from one store with another store's context authority is rejected before loading/decrypting its content. |

The shared buyer's access to both stores is deliberate: it makes cross-store
aggregation a detectable failure rather than merely checking unrelated accounts.
Authorized seller and buyer behavior remains positive acceptance, so tests do not
pass by making all private resources inaccessible. Internal UUIDs remain API and
fencing references; the tests exclude them from the Marts input object.

An isolated before-fix comparison loads the original lookup functions only into
a verification process. Four selected nonparticipant checks fail specifically
on denial-body equality with the original implementation, with no setup/teardown
errors or application source rewrite. The fixed implementation passes.

## Remaining review

Continue financial/bank/support response privacy, logs/telemetry and export paths,
SSR/cache/CDN behavior, CI/action/secret/image controls and actual provider data
handling. The dependency baseline and public catalog slice are separate evidence.
Independent assessment, production authority/operations and R-01/DEC-07 gates
remain open. This slice needs no schema migration or frontend changes.

## Recorded validation

- Final full backend/broker regression: **1,383 passed in 397.62s**.
- Focused conversation/security/offer/dialogue checks: **84 passed, one broker-only
  check skipped, in 10.15s**; that broker case is enabled in the complete run.
- Before-fix comparison: **four expected call failures in 3.36s**, specifically
  denial-body equality, with no setup/teardown errors. The proof asserted these
  outcomes and exited successfully; no application source was rewritten.
- Real-API ordered merchant-catalog and continuing-conversation/seller-confirmation
  browser journeys: **2 passed in 40.9s** on unchanged Frontend `2ef0ee6`.
- New-test Ruff/format, source hashes, tracker/coverage and whitespace checks pass.

The adjacent source snapshot pins the final guards/tests and reviewed context,
participant and encryption implementations. The final suite follows correction
of the new assertion's bytes-versus-text mismatch against the stored JSON envelope;
the earlier interrupted attempt is not counted as complete validation.
