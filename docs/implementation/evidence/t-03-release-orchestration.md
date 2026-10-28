# T-03 release orchestration validation

Local work based on Backend d838b46 / Frontend 7ae4996; not committed or pushed.

Implemented conditional release intents, durable submission/lookup recovery,
normalized counter-evidence retention, support cases with default-deny authority,
and read-only statement matching over local observation recording windows.
Merchant release flags now derive from immutable releases. Buyer receipt UI
separates recorded release from bank payout.

Verified before the environment restart:

- `MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_release_orchestration.py -xq`: 18 passed.
- Focused reconciliation/orchestration/dispatch/guarded release suite: 79 passed in 33.87s.
- Modified receipt component and browser spec ESLint: passed after formatting.
- Tracker validation and whitespace checks: passed.

Fresh validation after the environment restart (2026-10-28):

- Production Next.js webpack build: passed, including TypeScript/static pages.
- Full backend/broker run: 861 passed, two failures in 220.21s. One new test used
  the wrong fixture attribute; corrected to `scope.ident`. The other was local
  Elasticsearch disk-watermark allocation blocking, not a changed search path.
- Corrected guarded release plus five finance reconciliation cases: 13 passed
  in 8.22s. Finance fixtures now use explicit imports, avoiding duplicate test
  collection from a wildcard import.
- Elasticsearch regression after deleting regenerable Next build cache below
  the disk watermark: one passed in 2.70s. Application timeouts unchanged.
- Migration rehearsal: fresh/empty full revision roundtrip, history/scope guards,
  cumulative receipt protections, DST-safe backfill, populated rollback refusal
  and atomic rollback passed. Expanded populated intent/response/case/event
  immutability, monotonic holds, protected rollback and parent cleanup also passed.
- Final financial review suite: six passed in 4.08s, including missing evidence,
  real foreign-payout receipt rejection, authorization, nonce/revision safety and
  statement matching without money movement.
- Initial browser run: 29 passed; final flow reached recorded release but the
  new assertion compared string money with a number matcher. Corrected to BigInt
  comparisons. Final complete browser rerun: 30 passed in 4.5 minutes.
- Final targeted release/orchestration/finance suite after independent review:
  36 passed in 19.41s, including four post-approval economic alias regressions.
- Independent review found and fixed late approval-binding bypass; every approval
  now checks frozen economics before terminal shortcuts. Provider events are
  serialized across intents. No second ledger transfer is permitted.
- Recorded-release screenshot visually inspected; no broken layout observed.
  Buyer copy explicitly separates recorded eligible proceeds from bank payout.

See `docs/commerce/release-orchestration-and-reconciliation.md` for explicit
remaining validation and unavailable provider/coverage/support authority.
No live provider calls, real bank transfers or production deployment occurred.
