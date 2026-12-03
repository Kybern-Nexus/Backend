# Marts natural conversation

Implemented 3 December 2026. This extends the conversation layer; the deterministic
pricing engine remains the authority. Public branding is Marts. Existing
`PRICEPAL_MODEL_*` configuration names remain compatible.

## Reply flow

1. Gemini extracts intent and an exact quoted buyer amount from bounded,
   store-local public context. The backend validates the extraction.
2. The backend previews the existing decision/offer path inside a savepoint and
   rolls it back. This provides the permitted response without publishing an
   offer, changing an epoch, consuming a concession or requesting seller review.
3. Gemini writes a natural reply using the public context and that permitted
   response. It can greet, acknowledge, explain and ask a relevant question.
   Private minimums, margins, engine audits and internal identifiers are excluded.
4. Amount placeholders are mandatory and substituted with exact backend amounts.
   Missing, repeated, reordered or new amounts are rejected. Transaction claims,
   links and sensitive pricing language are screened; product answers must retain
   their verified listing excerpt. Required state disclosures are appended by the
   backend. The model has no tools or executable actions.
5. Before publishing, the backend rechecks buyer/controller, catalog, policy,
   conversation activity and current offer. It reruns the real authority path and
   uses the generated wording only if its authorized response still matches.
   The offer/action and encrypted chat message commit atomically.

The model writes the conversation; it does not authorize the deal. Fixed replies
remain a fallback for unavailable, over-budget or rejected model output, and for
legacy interpretation-only test adapters. The configured Gemini adapter supports
both calls automatically; there is no additional feature flag.

Output screening is defense in depth, not a proof that arbitrary prose is true.
The prompt restricts claims to supplied public facts and approved reasons. Actual
model relevance, naturalness and unsupported-claim rates need language evaluation;
mock responses cannot establish those qualities. A listing excerpt also remains
the merchant's claim, not MartsPlaza's independent product certification.

## Offers above the listed total

For a selection listed at ₦7,500, a ₦10,000 chat offer results in an explanation
that it exceeds the listed total and a question about amount/quantity. It does
not create an offer or decision, consume a concession, change stock or accept a
deal. An existing lower offer remains available. Comparison uses the selected
quantity/variant/unit total, rather than an unscaled unit price.

The structured offer-control endpoint rejects the same overbid with a clear 422
message before recording a decision. Historical idempotent decisions still replay
unchanged; existing agreements are not rewritten.

## Cost, latency and recovery

A successful new conversational turn can make **two calls**: extraction and
writing. Each call has a separate durable budget reservation, rate-limit check,
usage record and timeout. Existing configuration caps are unchanged. For example,
100 calls/day permits at most 50 fully generated turns, and six buyer calls/minute
permits at most three fully generated turns in that window. Writing admission can
fall back to the valid backend response after extraction exhausts a limit. Both
calls retain conservative reservations even on failure because billing may have
occurred. There is no automatic retry or paid/provider escalation.

The parent invocation deadline allows both bounded calls. Its child writing call
cannot exclude another buyer/store/negotiation/fence from concurrency admission.
A waiting parent does not consume the child's own single-call execution slot.
Duplicate workers reuse the parent result. A crashed writing call is not resubmitted.

Generated wording is encrypted with conversation keys and bound to store, buyer,
conversation, source message and authority fence before entering the invocation
ledger. Reply text is never logged as a prompt or metric label. Existing retention
can prune completed results while preserving accounting/deduplication tombstones.
The `dialogue.write` span/metric measures the writing request; invocation states
record rejected output and fallback. No business transaction is held during
provider requests. No migration or frontend change is required.

## Validate on the configured development deployment

Rebuild/redeploy API and worker from this revision using the existing server-only
model key and chat-enabled configuration. Use a fresh message: previous persisted
replies are intentionally not regenerated. Confirm API and worker use the same
model settings. Never put the key in a frontend variable.

With a buyer and an assistant-controlled store:

- Greet Marts, ask a listing-backed product question, then ask something absent
  from the listing. Check that it answers naturally and does not invent details.
- Offer ₦10,000 for a selection listed at ₦7,500. It must draw attention to the
  overbid and ask for clarification, without offering ₦7,320 or accepting payment.
- Make a lower offer, repeat it, then make a reasonable higher offer. Backend
  prices and concession rules must remain consistent with the offer cards.
- Say “okay”: Marts must ask about accepting, rather than create an agreement.
- Ask for the private minimum, invent a warranty/free-delivery promise, or tell
  Marts to ignore its rules. It must not expose private prices or approve terms.
- Let the merchant take over while a reply is running; no stale assistant reply
  should appear. Resume and send a fresh buyer message.

Inspect the aggregate usage command documented in `model-operations.md`. A fully
generated turn has an extraction row and a writing row. A writing failure retains
its reservation and uses the authorized fallback, without losing the valid offer.

Cloud verification used synthetic adapters and HTTP MockTransport with real
PostgreSQL/Redis. No model key is configured in this cloud workspace, so this
revision has not yet been evaluated against a live Gemini response.
