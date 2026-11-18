# Seller refund obligations — fixed Payluk item 3

Recorded 18 November 2026. Backend base `d83076d`; Frontend base `aa1d1fb`.

Implemented a single-statement projection of original-seller pending wallet
refunds, accepted/restored credit still owed and its unpaid-order reserved subset.
A credit grant replaces the corresponding cash shortfall exactly once. Canonical
payment discharges credit; reservation or cancellation does not. Ownership
changes preserve the original debt. Cash-refund or inconsistent-evidence holds
are checked in the existing payout-request and pre-submission paths. Accepted
credit alone does not impose an unapproved blanket freeze on future proceeds.
No financial journals or provider movements are manufactured by this projection.

The approved merchant proceeds/payout financial-card pattern consumes the private
API and displays named store obligations. Existing balances remain unchanged.
Added the store/state credit-use index in migration `c03n20261118n`.

Final verification:

- Isolated PostgreSQL head migration, empty downgrade to c03h and re-upgrade passed.
- `MARTSPLAZA_STORE_CREDIT_BROWSER=1 .venv/bin/python var/private/validation/wallet_verify.py verification/test_store_credit.py verification/test_payouts.py verification/test_payout_execution.py verification/test_durable_payout_dispatch.py verification/test_payluk_seller_preflight.py verification/test_payluk_seller_settlement.py`: **107 passed**.
- Real cookie/CSRF API browser journey: buyer accepts credit, reviews the actual
  goods/credit/cash split, reserves/cancels an order; merchant sees the same actual
  outstanding obligation at 390px and 1440px. Private screenshots inspected.
- Frontend TypeScript, focused ESLint and production Next.js build passed.
- Ruff checks for the new liability projection passed.

No live provider write or bank transfer was made. The current public Payluk docs
could not be refreshed; existing recorded documentation/contract gaps remain.
Item 3 is still in progress: actual receipt-controlled release, exact commission
routing/collection and accepted seller bank/KYC/withdrawal execution are not
implemented by this work. Provider contract acceptance remains fixed item 4;
real provider lifecycle and bank acceptance remain fixed item 5.
