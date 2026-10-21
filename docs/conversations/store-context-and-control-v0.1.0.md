# D-04 store context and control

Implementation contract, 2026-10-21. Builds on product v0.5.0, PricePal v0.1.0,
D-01 browser identity, D-02 exact catalog quantities and F-04 durable execution.
This foundation does not implement automated bargaining, authoritative offer cards,
agreements, purchase history integration, stock reservation or notification delivery.
Those remain P-01/P-02/P-03, commerce and E-05/E-07 work. The UI states that automated
replies are unavailable rather than implying a model is already selling.

## Relationships and privacy

A unique (store, authenticated buyer) conversation persists across separate
negotiations. A closed negotiation is retained in that history; another purchase
selection creates a new negotiation. Product/variant/unit/quantity are immutable
within a negotiation, enforced in PostgreSQL. Catalog quote validation checks the
selection when the session starts and secures no stock. Future offers must recheck
current catalog and stock through their owning modules. Legacy negotiation/bid/
finalize HTTP routes are unmounted; historical ORM tables remain for later commerce
replacement and maintenance tests. They are not a second active bargain API.

Only the buyer and current owning merchant can read a conversation. Writes require
an active store, an authenticated current browser session and the existing exact
Origin/CSRF boundary. Seller controls and decisions require the store owner; buyer
review requests require that buyer's explicit boolean consent to wait. Cookie
responses remain private/no-store. Request envelopes are bounded to 64 KiB and
message text to 8000 characters. Message client UUIDs are idempotent per thread and
author: a retry of the same normalized text/scope returns the existing encrypted
message; reusing it for different content fails. Browser retries preserve the UUID
while the page remains open. After reload/navigation, inspect history before
re-entering an uncertain message. Lists/history are bounded and paginated; the
initial workspace shows the newest 50 negotiation sessions. Complete large-history
navigation and merchant operational UX remain E-03/E-06.

Messages and extracted fact text use AES-256-GCM with random nonces and a dedicated
named key ring, independent of signing/JWT keys. Associated data binds the store,
buyer, conversation, row ID, author, author kind and negotiation link; fact binding
also includes the source message and fact kind. Ciphertext substitution fails
closed. Participants and the authorized store assistant can access this store's
content; this is not exclusive buyer–merchant end-to-end encryption. IDs/timestamps,
policy settings and structured review terms remain relational metadata protected
by database access controls and production storage/TLS controls. There is no claim
that every database column is application-encrypted.

A fact retains its source message and uncertainty. Only the source speaker can
confirm the interpretation. Speaker confirmation is not evidence of product truth,
a completed purchase, a price authorization or any other commercial commitment.
The assistant-context loader accepts server-assigned store/conversation/negotiation
scope, rechecks authority, and returns at most 50 messages/facts from that buyer's
conversation in that store. No other store's chat or private pricing fields are
returned. P-02 must assign scope outside the model, release the read transaction
before inference, and validate proposed facts through the decision engine. Public
response generation remains separate from raw-context interpretation.

## Policy versions and authority

Merchant policy versions are immutable. Store writes serialize on the owning store;
product overrides must belong to that store. Store policy is a full defaults-based
snapshot; product API rules may be sparse overrides of the effective store policy.
A product preference form submits the complete selection it displays. The effective
token identifies defaults-v1/store version/product version, so an assistant result
computed before a relevant change can be rejected. Policy updates advance affected
open negotiations' epochs and timer tokens, including manual sessions. Changes do
not rewrite past messages or grant authority to old generated results.

Visible defaults: balanced style; ordered protect_margin/close_sales priorities;
automatic selling allowed only within authority; below-minimum automatic-review
range zero/unset; payment secures stock; optional reservation 30 minutes; offer
validity 24 hours; seller inactivity handback 10 minutes. Preferences can combine
margin protection, closing sales, new customers, loyalty and larger orders. They
do not change product minima. Positive configured review range is only a private
merchant maximum for consideration, not permission to escalate every offer inside
it or approve below minimum. Engine-level small-gap ceilings, concession curves,
readiness/intent scoring and numerical tuning are explicitly DEC-13/P-01 work.
Nothing automatically escalates or bargains in D-04. Learning cannot edit merchant
permission versions without an explicit merchant command.

Controller, lifecycle and seller review are separate dimensions. Seller takeover
pauses PricePal; manual control suppresses automatic handback. A seller message
linked to a negotiation, takeover/manual action and review decision are qualifying
seller activity. General unlinked conversation and buyer messages do not reset the
seller inactivity timer. Controller changes advance an integer epoch and a fresh
UUID token together; PostgreSQL rejects mismatched updates. Jobs carry only the
negotiation ID and token. Persisted deadlines survive restarts and old/duplicate
jobs are harmless under the same store → conversation → negotiation lock order.
Early delivery reschedules the deadline. Pending review, disabled automatic sales,
store unavailability or paused online orders block automatic return. If an expired
handback is blocked by store availability, explicit seller resumption is available
after eligibility is restored; there is no unbounded polling job for a closed store.
Policy changes and review resolution refresh the applicable timer.

The trusted engine guard refreshes and locks current rows in the committing
transaction and compares both controller epoch and effective policy token. A stale
ORM object captured before external inference is not authority. P-01/P-02 must use
that guard before committing an assistant action, and additionally validate prices,
product facts, catalog availability, applicable exceptions and offer terms. Buyer
acceptance of an already valid authoritative offer is a separate P-03 command;
waiting for review must not silently extend expiry or prohibit that future path.

## Review and confirmation

A buyer can explicitly request the seller and consent to wait, independently of
future automatic exception eligibility. The request records consent and selection,
pauses automatic authority, creates no agreement and reserves no stock. A seller
can decline, or explicitly confirm an exact integer-kobo total and conditions for
that buyer/negotiation selection. Free chat and extracted facts never create a
review approval. Approval expires after 24 hours, changes no general minimum, and
creates neither an offer-card acceptance nor an order. The seller can revoke an
approval; the buyer can withdraw a pending request. Relevant commands advance the
controller epoch so in-flight assistant work cannot continue on old authority.
Conditions are seller-provided terms, not machine-verified evidence that a condition
has been fulfilled. P-01/P-03 must validate exact scope, expiry/revocation and every
applicable condition; ambiguity needs clarification rather than automatic waiver.
There is no generic automatic below-minimum authorization in this foundation.

Merchant presence, acceptance of online orders and physical business hours are
shown separately. An away merchant or closed physical store does not itself block
otherwise permitted online selling. The controller view does not claim the engine
or model is already implemented.

## Keys, operation and remaining work

Run `python3 scripts/init_compose.py` before rebuilding an existing local stack.
It preserves previous signing/broker/Grafana credentials and adds a dedicated v1
conversation key if missing. The ignored mode-0600 .env.compose contains the key;
never commit it. Only API and worker receive the conversation key ring in Compose;
indexer/dispatcher need no decryption key. Host development uses
CONVERSATION_ENCRYPTION_KEYS (JSON key ID → base64 32-byte key) and
CONVERSATION_ACTIVE_KEY_ID. Blank development keys disable content access with 503;
production requires a valid dedicated key ring. Key configuration errors hide the
input values. Keep previous key IDs while ciphertext references them, back up keys
separately and restart API/worker together for a rotation. Removing an old key makes
its old ciphertext unreadable. Re-encryption/retention/deletion workflows and
managed KMS integration remain release work; no automatic key destruction exists.

Migration head is d04b832e91fa. Compose runs it before the app/worker. Use /messages
for buyer conversations, /conversations for merchant conversations and
/selling-preferences (optionally ?product_id=UUID) for versioned preferences.
Inventory links to product overrides. Commands expose finite conversation.write
and conversation.control tracing/metrics without chat, prices or identifiers in
metric labels. The worker has an explicit ORM registry rather than depending on
HTTP imports. The full profile retains the previous 6112-MiB configured limits;
no extra service was introduced. Cloud VFS/memory headroom remains a development
constraint. Production capacity, security review, notification delivery, financial
partner behavior and final launch gates are not established by these checks.

DEC-05 is resolved for defaults, versioning, controller/review authority and
explicit seller confirmation. Its numerical engine-tuning portion is preserved as
DEC-13 gating P-01, rather than being silently marked implemented here.
