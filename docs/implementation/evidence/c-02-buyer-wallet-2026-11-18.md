# Payluk buyer wallet implementation validation — 18 November 2026

Backend base `6711cc4`; Frontend base `fc7b8bf`, plus this change set.

- **176 passed** in the combined isolated PostgreSQL suite. Files:
  `test_buyer_wallet_contracts.py`, `test_buyer_wallet_workflow.py`,
  `test_refund_buyer_fee.py`, `test_refund_contracts.py`,
  `test_deadline_refund_sources.py`, `test_paid_cancellations.py`,
  `test_payluk_capture_workflow.py`, `test_payluk_settlement_poll.py`,
  `test_payluk_settlement_guard.py`, `test_release_orchestration.py`.
- Final wallet-only recheck: **27 passed**, including unconfirmed unknown-quote expiry and preservation of confirmed unknown-payout reservations. Worker tests use production-style session expiration.
- Fresh migration through `c03j20261118j`, empty downgrade to `c03h20261117h`
  and re-upgrade passed. Populated wallet downgrade rejection is also tested.
- Coverage includes full approved cancellation refund into a verified wallet
  without bank details; exact credit/fee correlation; order accounting;
  encrypted retained evidence; wrong-owner/changed-quote rejection; fee consent;
  concurrent reservations; unknown create/execute recovery without duplicate
  writes; expiry; immutable financial fields; and late reversal holds.
- Frontend TypeScript, focused ESLint and Next production build passed, including
  `/account/wallet`. These do not substitute for provider-backed browser evidence.

Reproduce on an explicitly isolated, migrated `backend_verify` PostgreSQL database
and the verification Redis DB 15, with `TEST_DB_PORT` set to that disposable
instance: `MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q` followed by
these ten `verification/` paths. `verification/conftest.py` installs synthetic
settings and forbids actual provider sockets. Never run downgrade checks against
an application database containing real financial records.

The earlier actual sandbox fee/credit observations remain in the dated JSON
reports; this suite uses synthetic provider responses and does not prove actual
bank receipt, live custody, partial-escrow support or production readiness.

Fixed item 2's exact original-fee shortfall is owner-deferred. Keep the seller
liable and the outstanding refund visible. Partial/released-escrow/finality
contract acceptance remains item 4; full provider-backed lifecycle remains item 5.
Item 3 starts with the existing seller-release/payout contracts and the mapped
Payluk implementation sequence. Buyer payments and the new wallet flag stay off.
