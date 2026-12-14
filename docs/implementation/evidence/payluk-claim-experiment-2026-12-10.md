# Seller claim experiment — scoped acceptance

Backend base 34b4c83, new diagnostic implementation on 10 December 2026.

Actual staging calls succeeded using the previously owner-supplied test key. Two
new isolated synthetic buyer/seller pairs and ₦1,000 seller-paid escrows were
created/funded with Payluk test wallet top-ups. No production key, app order,
ledger, bank payout, refund or provider dashboard change was used.

- Claim fixture: early GET claim returned 400 `Escrow cannot be claimed yet` at
  10:24:36 UTC. Subsequent verify returned OPENED/ONGOING and seller history had
  no matching credit. Calculated eligible time: 2026-12-11T10:24:42Z.
- Separate dispute control: buyer dispute acknowledged 200 at 10:27:50 UTC;
  subsequent verify returned OPENED/DISPUTED and no matching seller credit.
- Canonical verify omits seller/buyer IDs; exact token/id/purpose/terms, supplied
  seller role (`isSeller=true`) and the journaled synthetic funding actor retain
  scope. Observed paidAt uses Unix seconds. Regression tests cover both shapes.
- The complete sanitized provider record is the adjacent JSON report. No actual
  `escrow.claimed` event, eligible claim, live-money release or deployed webhook
  arrival is claimed by this evidence. No synthetic signed controls were sent.

Local verification: 63 tests passed across claim diagnostics, exact-money/HTTP
transport and webhook authentication; no skips. Tests cover durable restart/death and concurrent-client
fences, timeout/no-retry, rate-limit backoff, test-only origin/key enforcement,
private file permissions, scoped role checks, timestamp eligibility, pending
acknowledgement guard, separate dispute scenario and authenticated import
provenance/deduplication. Provider HTTP outside MockTransport remains forbidden by
the verification fixture. Initial minimal test-tool dependencies were completed
before rerunning; the missing-dependency run was not accepted as verification.

Security Ruff, Python compile and tracker checks are recorded with this slice.
The standalone continuation artifact is private, key-free and outside Git. No
application migration or existing release safeguard changed. See the runbook for
the later eligible attempt and read-only EC2 callback correlation.
