# Merchant operational workspace

E-03 connects the approved merchant dashboard to owner-only operational and accounting facts. The first release has one store per merchant; staff access is not inferred from merchant identity.

## Read contracts

- `GET /api/v1/merchant/workspace/catalog`: whole-store published/draft/archived counts, exact low-stock count and up to four named previews. Current catalog totals exclude archived products. Low stock means fewer than five available base units (`on_hand_base - reserved_base`) for active variants in unarchived products. This is an attention threshold, not a stock reservation.
- `GET /api/v1/merchant/workspace/operations?days=7`: 1, 7 or 30 calendar days in the canonical store timezone (`Africa/Lagos` at launch), anchored to the payment-confirmed timestamp. Whole-store daily paid merchandise, paid order count and rounded average use immutable ledger allocations. Minor units are decimal strings, never frontend floating-point monetary authority. The chart is gross merchandise **before refunds**, excluding delivery, taxes and provider/platform charges. It is not net revenue or withdrawable proceeds.
- Operational queue counts cover the whole store, independently of reporting period and list pagination. Preparation/packed and dispatched queues exclude verified handovers and fully refunded quantities. An unresolved dispute means a case item without a terminal after-sale settlement; resolved cases leave the queue even if the original dispute record remains. Queue membership is not permission to dispatch; the order detail continues to enforce payment, cancellation, changed packing scope and refund fences.
- Deadline attention returns a whole-store overdue count and the next five deadlines. Preparation, accepted extensions, buyer-notified collection clocks, cancellation and handover use the persisted fulfilment lifecycle. A proposal never extends a deadline without buyer acceptance. Readiness stops the preparation clock; acknowledged readiness starts collection. Deadline previews link to the actual order, which owns the allowed actions.
- Marts activity reports open assistant-assigned sessions, whole-store pending seller reviews, up to five named review previews, and agreements made during the last seven elapsed days. An agreement is not payment; assignment does not assert model health or a reply in progress. The preview does not decrypt or expose messages, private minima or customer banking information.

Both workspace routes use validated HTTP-only cookie sessions, canonical merchant ownership, suspended/deleted-store guards, and private/no-store cache headers. Clients cannot choose an owner/store identity. Bounded `merchant.workspace.catalog` and `merchant.workspace.operations` attempt/duration signals carry no names, amounts, IDs or conversation content.

## Existing authorities retained

The dashboard reads `/api/v1/commerce/proceeds` for held, disputed, available and processing amounts, and links to the existing proceeds/payout-history and verification screens. No sales-chart calculation becomes a financial balance. Missing or failed accounting reads show Unavailable, not zero. Payout readiness comes from the authoritative response, never a store badge or prototype identity claim.

Merchant presence and accepting-orders settings remain independent, using the existing guarded store update with CSRF protection. Being away does not silently pause orders. Catalog, conversations, order decisions and payout actions remain in their domain workflows; this module introduces no payment or stock mutations and no schema migration.

## Activation boundaries

E-03 provider-independent implementation does not enable Payluk custody/refunds/KYC/bank payouts, GIGL delivery, privileged support identity or external notification delivery. These are explicitly retained in T-03/T-05, E-04 and E-05 respectively. The dashboard preserves unavailable/disabled states until the corresponding trusted provider/authority contracts are accepted. It makes no claim of live transfer, model-provider availability, customer-notification delivery or production deployment.
