# Initial threat model and verification baseline

Version 0.1.0, 2026-10-20. Engineering design baseline, not a security assessment
or launch clearance. Security/operations owners and SLOs remain DEC-07.

## Boundaries and assets

Untrusted buyer/merchant browsers cross the TLS/API boundary; API authorization
crosses tenant/store and staff-role boundaries; PricePal language/model output is
untrusted relative to the decision engine. PostgreSQL is authoritative; queues,
Redis, search and CDN hold derived or temporary state with separate trust/access
rules. Provider callbacks and financial partners are external trust boundaries.
CI/package registries/build artifacts form the software supply-chain boundary.

Protect session/refresh credentials and signing keys; private merchant minima,
conversation histories and buyer details; precise inventory, agreements and
financial allocations; immutable audit evidence; and provider/bank credentials.
Public products and their cache entries must never inherit private data.

## Threat / verification register

All controls below are required future verification unless explicitly described
as baseline checks. No row claims a future feature is already secure.

| Threat | Required mitigation / negative verification | Work / state |
| --- | --- | --- |
| Cross-store object access, role spoofing | Buyer/merchant/stranger matrix on every object, list and realtime subscription; forged roles cannot authorize | D-01/D-04/E-04; existing order/notification checks cover limited legacy paths |
| Access/refresh theft, replay or swapping | HTTP-only/Secure cookies, minimal signed access claims, hashed rotating refresh families, server revocation; expired/forged/revoked/replayed credentials fail; refresh never authorizes API data | D-01; agreed browser contract v0.2.0, implementation pending |
| Login/refresh CSRF and session fixation | Session-bound CSRF, exact Origin checks including hostile same-site sibling, new session on login/elevation, concurrent rotation policy | D-01, pending |
| OAuth callback/state replay and unsafe linking | PKCE/nonce/state, validated callbacks, no unverified email linking, no tokens in redirects | D-01, pending |
| Minima/history disclosed through prompts or errors | Decision authority separate, prompt injection cannot query minima or other stores; strict output allowlist and log redaction | P-01/P-02/D-04, pending |
| Stock oversell/payment double-settlement | Concurrent stock updates, idempotency records, transactional boundaries and reconciliation; reordered/duplicate callbacks cannot repeat effects | C-02/T-01; limited legacy rollback/idempotency checks exist, redesigned guarantees pending |
| Forged provider delivery/payment proof | Verified signatures, replay/timestamp handling, trusted handover codes; gateway success alone is not custody proof | C-02/T-02/T-03, pending provider validation |
| Unauthorized refund/release/payout | Item-level holds, authorized support actions, dual evidence/audit where required, bank/KYC/step-up checks, dispute freezes affected units | T-03–T-05/E-04, pending |
| Malicious uploads and stored XSS | Type/size/content validation, isolate untrusted media origins, authorization on private blobs, CSP/output encoding | D-03/E-06/R-03, pending |
| Shared-cache/SSR/private-chat leakage | Explicit cache boundaries; no cookies/private bodies in public keys, logs or search indexes | D-01/D-03/F-05/E-06, pending |
| Queue duplication, poison payloads and stale deadlines | Outbox, idempotent consumers, versioned events, schema/size limits, DLQ and controlled-clock recovery tests | F-04/F-05, pending |
| Credential leaks through settings, URLs or CI artifacts | Redaction/sanitized startup errors, no `.env` artifacts, explicit browser settings allowlist, secret scanning | F-01/F-02 and R-03 local controls/history gate implemented; credential revocation, GitHub retained copies and remote acceptance remain open |
| Supply-chain compromise / malicious PR | Read-only PR token, no PR registry credentials, pinned actions, dependency/secret/image scans, protected branches | R-03 action pins/dependency/history/deployment-image gates implemented; candidate image clearance and branch/CD protections remain open (BASE-06/11) |
| Test fixture targets live services | Fixed isolated database, Redis DB15, loopback-only overrides, explicit integration opt-in, synthetic provider settings and HTTP/email tripwires | F-06 harness implemented; cannot detect a deliberately configured local tunnel to production |
| Abuse, credential stuffing and resource exhaustion | Per-principal/IP limits, request/attachment/model budgets, bounded provider IO and retry/backoff, meaningful overload tests | F-02 partial bounded IO; D-01/R-02 remaining |
| Deleted/tampered audit or unrestorable data | Durable restricted audit, append-only permissions/retention and restore/incident exercises | F-05/R-04, pending |

## Selected baseline

Use OWASP ASVS 5.0 Level 2 as a provisional verification baseline for the web/API
application, augmented with marketplace invariants INV-01–INV-12, provider webhook
checks, model/tool abuse checks and the browser contract. This selects a review
framework; it does not claim ASVS conformance, map every control, or settle legal
financial obligations. Maintain an explicit control-to-test map during domain work.

At minimum preserve existing PostgreSQL isolation/rollback/idempotency checks;
exercise missing/forged/expired/unauthorized subjects and deterministic deadlines;
use browser tests for real cookie/CSRF/storage/SSR behavior once D-01 lands.
The initial browser harness mocks unauthorized APIs and blocks external browser
requests. It is not an end-to-end backend authorization or refresh implementation
test. F-06 success means the harness works, not the above threats are resolved.

Retest affected boundaries after every auth/financial change; obtain independent
security review before G-03 clearance. Never publish live cookies, tokens, bank
records, private chats or raw sensitive browser traces in CI artifacts.
