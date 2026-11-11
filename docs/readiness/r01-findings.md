# R-01 findings and dispositions

Local candidate review, 8 November 2026. These dispositions distinguish repaired
configuration defects, implementation gaps and external acceptance. A passing
suite does not close an unimplemented requirement.

| Finding | Disposition | Evidence / next action |
| --- | --- | --- |
| R01-F01 — guests cannot negotiate before registration | **Repaired; local acceptance passed.** | Stable guest participants, atomic verified-account claim and preserved encrypted history/offers. Real-cookie negative/concurrency checks and actual cart/chat/login/registration browser journeys recorded in `../implementation/evidence/r-01-guest-conversations-2026-11-08.md`. External/manual acceptance remains separate. |
| R01-F02 — supporting-service logs can fill the development disk | **Repaired; regression passed.** | RabbitMQ/Tempo logs totaled approximately 4.7 GB; all Docker JSON logs totaled approximately 5.2 GB. Applied the existing bounded/non-blocking logging policy to every Compose service. Named volumes preserved; no search disk-watermark override. |
| R01-F03 — E-07 health memory increase exceeds the Compose envelope | **Repaired; regression passed.** | All configured service caps totaled 6,208 MiB, exceeding the six-GiB budget. Health receiver reduced from 128 to 64 MiB; existing resource-budget assertion retained. Receiver readiness and probe subprocess checked at the new limit. |
| R01-F04 — main specification still says commission is undecided | **Documentation corrected.** | Reconciled it with the already approved 3% pre-promotion basis, proportional commission reversal and qualifying 30-day waitlist waiver. Provider charges/taxes remain unverified. No commercial decision was invented or changed. |
| R01-F07 — 320px conversation loading shifts the footer | **Repaired; final regression passed.** | Expanded real-API web-quality coverage to 320px. A short Suspense fallback caused CLS 0.124; reserving the approved workspace layout reduced observed 320px bargaining CLS to zero without changing the 0.1 threshold. |
| R01-F05 — live partner and real-device evidence unavailable | **Open external acceptance.** | Accounts are being prepared by the owner this week. Follow `partner-acceptance-plan.md`; sandbox/local fixtures cannot establish real custody, serviceability, bank outcomes, sender alignment or device delivery. |
| R01-F06 — manual accessibility/model quality and sponsorship scope | **Open scoped acceptance.** | Keep keyboard/screen-reader/theme/device review, actual-model quality/cost review and any ad-launch decision explicit. A mapped assertion, axe result or future-feature label is not full scenario acceptance. |

## R01-F08 — purchase eligibility producer (9 November)

The default source previously always returned unknown, even though T-02/T-04/T-05
now provide local receipt/resolution facts. The bounded local adapter now uses
that evidence for registered buyer/store eligibility; guests, legacy/incomplete
records, uncertain refunds and truncated scans stay unknown. See
`../pricepal/local-purchase-history.md`. Actual-model recall/detail quality and
provider/capacity acceptance remain separate. Final candidate results are in
`../implementation/evidence/r-01-purchase-history-2026-11-09.md`.

## R01-F09/F10 — physical-store availability and pickup policy

F09: the storefront's hours-provided label did not say whether the physical
store is currently open. Listed-hours open/closed/unknown state now has its own
pill, independent of device presence and online-order acceptance. Actual browser
checks cover Marts sales while away/closed and explicit sales-policy/pause denial.
See `../implementation/evidence/r-01-store-availability-2026-11-09.md`.

F10 / DEC-14 was resolved by the owner: always restrict pickup to listed hours.
Server time now gates code issuance and handover; codes expire at closing time.
Unknown hours deny pickup, setup requires an actual opening period, and stale
hours edits are rejected. Online sales/delivery remain separate. Buyer checkout
and paid orders show the schedule; actual physical pickup remains separate
acceptance under MP-07. Final regression results are recorded in the report.

## Guest negotiation implementation acceptance

The implementation retains account authentication for checkout. Its local
acceptance boundaries are:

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

Local acceptance now includes guest negotiation itself, not only guest-cart
continuity. Manual/device/provider checks remain explicitly separate.

## Tracker correction

D-01 had been downgraded because guest negotiation/history continuity was missing.
After implementing the participant/claim boundary and passing the real API/browser
regressions, its local verification and the previously verified dependent chain
(D-02/D-03/D-04/P-01/P-03/P-02/E-01) are restored with retained earlier evidence
and new D-01-attributed evidence. This does not certify live OAuth, production
operations, external providers or manual/model-quality acceptance. R-01 stays
in progress until those remaining scoped gates have evidence.

## R01-F11 — keyboard dialog containment (11 November)

Local keyboard acceptance passed; final affected regression is recorded in the
keyboard evidence. The shared native modal supplies background inertness, explicit
Tab/Shift+Tab wrapping and connected-opener restoration for offer/deal/stock/
availability screens. Five real-API checks pass, including required field
validation, protected dismissal during uncertain stock response, same-command
retry and exact single stock change. Human screen-reader, physical device and
other manual accessibility acceptance remain open. See
`../implementation/evidence/r-01-keyboard-dialogs-2026-11-11.md`.
