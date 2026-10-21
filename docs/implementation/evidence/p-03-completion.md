# P-03 — versioned offers, summaries and agreements

2026-10-21. Local Backend/Frontend development continuation after P-01 acceptance.
[Protocol, scenario mapping and review](../../pricepal/offers-v0.1.0.md).
[Source snapshot](p-03-completion-source-snapshot.json).

Implemented immutable per-selection offers, independent 24-hour deadlines,
server-validated source pricing, direct seller confirmations and review-backed
exceptions. Direct merchant issuance cannot be forged by buyers, does not invent
waiting consent and leaves the catalog minimum unchanged. Each fresh explicit
seller confirmation authorizes its own scoped day; automated actions cannot extend
old offers. Revoking a source review blocks its unaccepted offers.

Five-minute signed summaries bind buyer, offer and current epoch. Preparing one
creates no agreement; strict explicit product/conditions and unresolved-delivery
acknowledgements are mandatory for acceptance. Duplicate/concurrent acceptance
creates one immutable agreement. Current catalog/policy/unit/stock and source
permissions are rechecked, while accepted price/deadline survive later repricing.
Accepted negotiations close without closing the buyer/store conversation.

Named conversation cards support exact bids, per-version expiry/status/history,
seller confirmations, explicit summary acceptance and persisted lost-ack command
UUIDs. Pending seller review is withdrawn when the buyer accepts an existing offer.
Agreement history remains accessible to participants after store closure; new
commercial actions still require the active-store write boundary.

Payment-secured acceptance reserves nothing and creates no order. Delivery/pickup
and fees remain visibly unresolved before checkout. Reservation-backed acceptance
fails explicitly until C-02 supplies the real durable hold; no false stock promise
is returned. C-01/C-02/E-05 handoffs are recorded. P-02 owns language intent, replies
and automatic summary prompting; chat text alone creates no agreement.

## Final executed checks

- `.venv/bin/python scripts/run_local_broker_verification.py`: **316 passed in
  37.74s**, including 16 offer integration cases and enabled offer telemetry checks.
- `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e`:
  **12 passed in 55.0s**. Covers buyer explicit summary acceptance, review-backed
  seller offer/conditions and direct seller price without a review. A prior run
  selected the previously closed negotiation before asynchronous creation finished;
  the corrected test waits for the open selection and reads its actual selected
  value. The final full run above is clean.
- `npm run build -- --webpack`: passed on final component sources; type check
  passed. Selected changed frontend ESLint checks passed. Known repository lint
  baseline findings are not claimed fixed by this work.
- `PYTHONPATH=. .venv/bin/python scripts/verify_offers_migration.py`: disposable
  empty -> head p03b821ed563c -> p01f812bc901a -> head passed; offer/agreement tables
  and context indexes inspected. Scratch database removed in finally. Direct seller
  rows deliberately prevent downgrade into the older source constraint; no implicit
  deletion is performed to force that incompatible downgrade.
- `PYTHONPATH=. .venv/bin/python scripts/verify_offers_startup.py`: source API
  lifespan, Redis initialization and offer/summary/acceptance routes mounted.
- Selected Python Ruff F, repository whitespace and tracker validation passed.

General review found no unresolved correctness issue within these tested decision
and merchandise-agreement boundaries. This does not certify the whole marketplace
for production. Real verified-history/comparison producers, reservation activation,
checkout/payment, notifications, audit retention, runtime rollout and representative
load/security testing remain with their owning work items.

No push, deployment, normal development database reset or host-port changes.
Running development images were not rebuilt; app containers are restored to the
existing images after host builds and isolated checks. No real provider calls or
credential changes; sources and browser accounts are synthetic.
