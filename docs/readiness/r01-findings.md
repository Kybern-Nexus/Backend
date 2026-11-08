# R-01 findings and dispositions

Local candidate review, 8 November 2026. These dispositions distinguish repaired
configuration defects, implementation gaps and external acceptance. A passing
suite does not close an unimplemented requirement.

| Finding | Disposition | Evidence / next action |
| --- | --- | --- |
| R01-F01 — guests cannot negotiate before registration | **Open application gap; blocks BUY-01/BUY-02/MP-01 acceptance.** | Conversation creation/read/negotiation routes depend on `current_user`; `Conversation.buyer_id` requires a user record. Guest-cart linking exists, but guest conversation/offer linking does not. Implement the owned guest conversation lifecycle and claim flow; retain participant isolation. |
| R01-F02 — supporting-service logs can fill the development disk | **Repaired; regression passed.** | RabbitMQ/Tempo logs totaled approximately 4.7 GB; all Docker JSON logs totaled approximately 5.2 GB. Applied the existing bounded/non-blocking logging policy to every Compose service. Named volumes preserved; no search disk-watermark override. |
| R01-F03 — E-07 health memory increase exceeds the Compose envelope | **Repaired; regression passed.** | All configured service caps totaled 6,208 MiB, exceeding the six-GiB budget. Health receiver reduced from 128 to 64 MiB; existing resource-budget assertion retained. Receiver readiness and probe subprocess checked at the new limit. |
| R01-F04 — main specification still says commission is undecided | **Documentation corrected.** | Reconciled it with the already approved 3% pre-promotion basis, proportional commission reversal and qualifying 30-day waitlist waiver. Provider charges/taxes remain unverified. No commercial decision was invented or changed. |
| R01-F07 — 320px conversation loading shifts the footer | **Repaired; final regression passed.** | Expanded real-API web-quality coverage to 320px. A short Suspense fallback caused CLS 0.124; reserving the approved workspace layout reduced observed 320px bargaining CLS to zero without changing the 0.1 threshold. |
| R01-F05 — live partner and real-device evidence unavailable | **Open external acceptance.** | Accounts are being prepared by the owner this week. Follow `partner-acceptance-plan.md`; sandbox/local fixtures cannot establish real custody, serviceability, bank outcomes, sender alignment or device delivery. |
| R01-F06 — manual accessibility/model quality and sponsorship scope | **Open scoped acceptance.** | Keep keyboard/screen-reader/theme/device review, actual-model quality/cost review and any ad-launch decision explicit. A mapped assertion, axe result or future-feature label is not full scenario acceptance. |

## Guest negotiation implementation acceptance

The existing authentication requirement must not simply be removed. The next
implementation needs to demonstrate:

- Server-owned expiring guest identity in an opaque HTTP-only cookie; CSRF,
  abuse budgets, store scoping and no arbitrary client-supplied buyer identity.
- Guest-owned conversation, message and negotiation access, including denial for
  another guest, another buyer, another store and expired/revoked guest sessions.
- Encrypted conversation records and a bounded, reference-only model projection;
  no cross-store private history and no guest authority over merchant pricing.
- Atomic, idempotent sign-in/registration claim using proof of the current guest
  session. Preserve cart, valid offers and conversation context. Handle a buyer's
  existing relationship with that store without losing or exposing messages,
  rewriting immutable audit facts or duplicating negotiation/stock authority.
- Rotate/revoke the guest proof after claim, and fence stale tabs/jobs against
  changed ownership and controller epochs. A replay cannot claim another account
  or create additional agreements, reservations or orders.
- Preserve explicit card acceptance, expiry, exact quantity and stock rules;
  registration/account verification remains mandatory for order placement.
- Real browser journeys from shared store link through guest negotiation and
  registration, including stale cookies, concurrent claims, existing buyer
  relationships, separate stores and failed registration recovery.

These are concrete acceptance boundaries for the missing approved feature, not
permission to reinterpret guest-cart continuity as guest-negotiation completion.

## Tracker correction

D-01 criterion 3 previously claimed guest linking was verified. The available
implementation covers guest-cart linking, not the promised guest conversations
and offers. That criterion is now pending and D-01 is implemented rather than
verified. The tracker requires verified prerequisites, so D-02, D-03, D-04, P-01,
P-02, P-03 and E-01 also move to implemented while retaining their passing local
criterion evidence. This is a correction to readiness claims, not removal of
completed feature code or a claim that all seven modules are broken. Restore
verification only after the missing prerequisite and relevant regressions pass.
