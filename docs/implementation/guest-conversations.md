# Guest negotiation and account carry-over

Guests use the existing expiring HTTP-only guest cookie; they do not receive an
access/refresh token or a fabricated `User`. `POST /api/v1/conversations/guest-session`
shares the cart's idempotent, CSRF-protected guest bootstrap. Invalid account
cookies never silently become guest credentials. An expired/claimed guest proof
requires explicit recovery; a valid guest session is never silently replaced.

## Stable identities, explicit claims

`conversation_participants` provides a stable identifier for registered users and
guest sessions. Existing users retain their exact IDs through migration backfill
and an insert trigger. Conversation buyers, message authors, confirmed fact
speakers, seller-review buyers and offer issuers refer to that table. Agreements,
orders, banking, notifications and browser account sessions remain user-bound.

Verified password login and OAuth share the existing guest-cookie claim. In the
same transaction, it carries over the cart, links the guest session, writes one
immutable `conversation_guest_claims` receipt and assigns its participant to the
account. Competing claims have one winner; rollback restores all ownership/cart
changes. The guest cookie is removed by the account-login response and cannot be
replayed to read or claim history afterward. Claim ownership cannot be rewritten.

Conversation IDs, participant IDs, author IDs and encrypted ciphertext remain
unchanged. Encryption is bound to those original identities. Historical messages
are not moved, decrypted/re-encrypted or attributed to a different speaker.
Account-owned participant aliases are grouped only within the same store. The UI
lists one buyer/store relationship and reads its messages/negotiations together;
each message/fact is decrypted using its original conversation binding. Old deep
links remain authorized and resolve to the canonical store thread. Starting a new
conversation after registration reuses that relationship.

## Authority and concurrency

Guest proof permits only its scoped conversation, negotiation, offer and seller-
review operations. Private merchant audit/policies/control/decisions, account
sessions, agreement confirmation and order placement still require authenticated
account authority. Registration does not accept an offer, reserve inventory,
create an order, move money or change a merchant's minimum/style instructions.
A valid offer retains its terms and original expiry. The buyer must sign in,
review a fresh summary and explicitly confirm before any agreement/reservation.

Claim increments the affected conversation activity and negotiation control
fences. Prepared summaries and in-flight model results cannot silently survive
changed ownership. Existing original seller-handback/offer deadlines are not
extended. A guest conversation in the merchant's own store is closed on claim;
it does not grant permission to buy from oneself.

Anonymous reads take compatible shared locks on the guest proof; writes and
claims serialize against it. Thus an old-cookie read cannot cross the claim and
see account history that was not previously authorized. Blocking database work
in the async guest dependency runs in the thread pool, not on the API event loop.
Account-before-participant mutex ordering matches login and stock-reservation
acceptance. Writes/model revalidation share the stable owner mutex; history reads
use SQL subqueries rather than materializing an unbounded list of alias IDs.

The Marts context remains store-private and bounded. It combines only history
owned by the claimed account within that store; no cross-store chat, invented
purchase history or new pricing authority is introduced. Model rate accounting
counts the account's claimed aliases together, so claiming another guest identity
does not reset the buyer's model-call budget. External notification recipients
resolve to an eligible actual user; an unregistered guest does not acquire an
email, account inbox or push subscription by implication.

## Browser flow

The approved conversation workspace remains the screen. A guest notice provides
sign-in/registration actions, and active offers clearly prompt sign-in before
summary confirmation. A validated same-origin conversation return path is a
navigation hint in session storage, never an authentication credential. It
survives registration/verification in the same tab, and is cleared after role
selection/login or logout. Tampered external/arbitrary paths are rejected.

Guest bootstrap and cart bootstrap use the same cross-tab browser lock and
server-signed challenge. Managed product selection, exact server quotes and the
explicit cart/offer controls remain unchanged. API failures do not become demo
conversations or a successful deal. Private routes remain noindex/no-store.

## Configuration and deployment

`GUEST_CONVERSATION_WRITE_PER_MINUTE` defaults to 60; the hashed network-peer
budget `GUEST_CONVERSATION_IP_PER_MINUTE` defaults to 180. Compose exposes the
corresponding `MP_` variables. Existing guest-creation, body-size, model global/
store/buyer/cost/concurrency and session-expiry controls still apply. Redis failure
rejects guest writes before they append messages; it does not invent a new identity.

Migration `r01a20261108a` adds/backfills participant identities and immutable claim
receipts and replaces five user-only conversation foreign keys. Expand the schema
first, then deploy compatible workers, API and frontend before producing guest
work. Registered IDs are unchanged, so old registered-only references retain their
meaning. Do not enable guest producers with old account-only workers.

Downgrade refuses to discard guest participant data. Plan retention/roll-forward
or a reviewed export rather than disabling that guard. The disposable migration
check is `python scripts/verify_guest_conversation_migration.py`. No production
rollback or independent security acceptance is claimed by this local check.
