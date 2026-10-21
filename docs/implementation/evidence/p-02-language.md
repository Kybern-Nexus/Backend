# P-02 synthetic language corpus — 2026-10-21

P-02 remains in progress. Added a versioned 20-case synthetic corpus covering
English/Pidgin bargaining, numeric amounts, ambiguous quantity basis, acceptance,
handoff, instruction injection and fabricated amount extraction. Offline fixtures
exercise deterministic safeguards; they do not measure model language quality.

The evaluator separates three deliberately faulty extraction fixtures from the
17 live language cases. Default execution is offline. Explicit live execution
has a three-request default and a maximum of 17 sequential requests, no retries,
no database/customer reads and no raw model output. It bypasses the application
budget ledger; provider project billing applies. No live calls were made.

The corpus exposed a rejected currency format with a space after the naira
symbol. Exact source-grounded parsing now accepts that format without changing
unit/total clarification, money precision or seller authority.

Validation: 68 targeted dialogue/protocol/corpus/transport checks passed. Selected
Ruff checks passed. Previous full-stack evidence remains in p-02-replies.md;
that suite has not been rerun for this checkpoint. Richer grounded product
answers, live model evaluation and production usage/retention controls remain.
