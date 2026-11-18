# Payluk seller settlement preflight — 18 November 2026

Backend base `209e985` plus this change set. Fixed checklist item 3 is in progress.

**74 passed**, using a disposable migrated PostgreSQL database, isolated Redis
and synthetic settings; automated tests prohibit external provider sockets:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q \
  verification/test_payluk_seller_settlement.py \
  verification/test_payluk_seller_preflight.py \
  verification/test_release_orchestration.py \
  verification/test_buyer_wallet_contracts.py \
  verification/test_buyer_wallet_workflow.py
```

The disposable database was migrated to head, empty-downgraded to c03h and
re-upgraded before testing. The seller preflight owns its transaction and is
tested with production-style session expiration. No new migration was needed.

Meaningful cases include frozen sale economics, missing handover, full receipt,
subsequent dispute invalidating a prepared release, outstanding wallet refund,
changed seller profile, unknown order reference, canonical settlement review,
gross-versus-net confusion, wrong currency/customer/escrow, nonfinal credit,
seller claim, stale proof, and unproven commission/delivery. Report generation
creates no journal, release intent or financial action. Evidence is not converted
into TrustedRelease or bank receipt.

Separate authenticated sandbox work only read an existing synthetic seller's
history. Its net/fee observation and public source hashes are retained in
`payluk-seller-contract-2026-11-18.json`. It is not a new application release test,
commission collection or bank withdrawal. Private payloads remain ignored.

Actual release/commission/withdrawal execution is not implemented by this slice.
The commission/fee split, waiver representation, release-policy controls and
seller KYC contract require provider confirmation under existing item 4. The
complete provider-backed lifecycle remains item 5. The owner-deferred original
refund-fee shortfall is unchanged.
