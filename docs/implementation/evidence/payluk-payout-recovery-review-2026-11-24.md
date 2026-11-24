# Payluk review issue 1: read-only payout recovery

Date: 2026-11-24. Baseline: Backend `dff09d9` plus this working-tree fix.

## Problem and example

The application-created Payluk client could create another withdrawal intent
after a transaction lookup raised `PaylukAPIUnavailable`. It also called
`verify_payment` for pending transactions. Verification is the second, executing
step of the payout protocol; it is not a status read.

For example, a merchant requests a ₦10,000 payout and Payluk processes it, but
the response is lost. An unavailable follow-up lookup cannot establish whether
the bank transfer ran. Issuing financial commands during that lookup risks
repeating execution without an accepted provider idempotency guarantee.

## Change

`PaylukPayoutAdapter.lookup` now calls only the transaction-read API. Missing,
unavailable or timed-out reads return no observation. Pending reads remain
pending. Neither path creates or verifies a withdrawal, including repeated jobs
and application-created clients. Initial submission retains its existing
create-intent and verify steps behind the durable submission fence.

The existing payout runner marks missing observations unknown and keeps funds
reserved. The dispatcher schedules bounded read-only recovery, then opens a
review case when its lookup budget is exhausted. A crash between intent creation
and execution can therefore require reconciliation; it does not permit automatic
execution based solely on a failed status read.

## Verification

The new regression tests reproduced two failures before the fix: unavailable
and pending recovery with the application-created client both attempted extra
calls. After the fix:

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_payout.py verification/test_payout_execution.py::test_timeout_keeps_processing_then_lookup_succeeds_without_resubmit verification/test_payout_execution.py::test_crash_after_claim_and_empty_lookup_never_repeats_submission verification/test_durable_payout_dispatch.py --tb=short
```

Result: **22 passed**. This covers the real Payluk adapter's injected and
application-created client branches with mocked provider I/O, plus real isolated
PostgreSQL reservation, timeout, crash, watchdog, duplicate-event, concurrency
and bounded recovery behavior. No external payment or payout was initiated.

The isolated `backend_verify` database was upgraded from `c03d20261117d` to
`t02f20261123a` before the successful integration run. No application database
was migrated. The initial integration attempt stopped at fixture setup because
that verification database lacked `payluk_sandbox_checkouts`.

Changed-file Ruff comparison introduces no new findings. The test file is clean;
the adapter retains six existing findings (two FURB162 and four BLE001).
Whitespace validation passes.

## Review queue

Issue 1 is fixed and validated. The remaining review issues are still open:
provider evidence validation for release/payout, payout fees, KYC authority,
shipping category interface, placeholder parcel/contact data, deployment
validation gates, and completion/tracker accuracy. Automatic OAuth linking also
requires a separate security-policy review. This fix does not certify any of
those areas or live provider acceptance.
