# P-02 foundation — 2026-10-21

Status: **in progress**, not release acceptance. See the
[model/data/cost decision](../../pricepal/conversation-model-v0.1.0.md) and
[source snapshot](p-02-foundation-source-snapshot.json).

Implemented bounded structured interpretation, exact quoted money parsing,
ambiguous-acceptance clarification, store-local public context and current-offer
projection. No private floor/audit/summary token/ID field enters the provider DTO.
Conversation text is untrusted and supplies no approval/consent authority.

The Gemini adapter is replaceable and disabled by default. Gemini 3.1 Flash-Lite
has a free tier for synthetic development; real customer traffic is planned for
the paid tier with the documented data-use distinction. No credentials were
added, no provider requests were made, and no paid fallback was activated.

Invocation preparation and post-inference checks cover controller epoch, policy,
catalog version, conversation activity and offer validity. No business database
connection is held during inference. The activity trigger avoids relying on UUID
ordering for detecting intervening messages.

Shared PostgreSQL budget admission serializes the final daily slot between
independent connections and deduplicates concurrent requests for a message.
Reservations remain charged after timeout/unavailability/crash uncertainty;
automatic retries cannot multiply provider calls. Completed proposals replay only
under the same fence. Reported input/output/thinking tokens remain separate from
estimated budget reservations; missing reported usage is null. Application spans
and duration/outcome metrics use finite names and exclude raw context.

## Executed checks

- `.venv/bin/python scripts/run_verification.py --integration`: **371 passed,
  five skipped, 42.07s**. The skipped broker checks require the separate broker opt-in.
- After adding enabled dialogue-telemetry, parallel budget-admission and malformed
  Unicode/nesting checks, final focused run:
  `MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_dialogue.py verification/test_dialogue_gemini.py verification/test_dialogue_service.py verification/test_settings.py verification/test_telemetry.py -q --tb=short`:
  **94 passed in 5.17s**. These overlap the broad run and must not be added together.
- `PYTHONPATH=. .venv/bin/python scripts/verify_dialogue_migration.py`: disposable
  empty database -> head -> P-03 head -> head passed, verifying activity trigger,
  invocation ledger and usage columns. The generated scratch database was removed.
- Isolated `backend_verify` upgraded to `p02c154ba896f` successfully.
- `scripts/evaluate_dialogue.py` default command listed three invented smoke
  cases and explicitly made no requests. Live mode was not executed.
- Selected Ruff F checks, whitespace checks, example Compose YAML parsing and
  tracker validation passed. Existing host-port defaults 5433/6378 preserved.

Initial PostgreSQL verification needed the sandbox's network permission; rerunning
with loopback network access passed. A fixture used a UUID as its store display
name; the projection test now assigns a human-readable synthetic name rather than
treating that fixture value as an application leak. Seller-issued offers require
the established explicit resume before PricePal can act; tests honor that rule.

## Remaining acceptance

No background worker or HTTP route invokes the adapter yet. The ledger stores
interpretation proposals, not accepted offers or executed actions. Durable
assistant response/action commit, authorized natural explanations, explicit
PricePal attribution, user-facing fallback and real conversation integration
remain. Full synthetic-language/injection evaluation and a provider smoke check
are still required; mock success does not prove live model quality/compatibility.
Retention and usage dashboards/alerts also remain before production activation.
No frontend changes, deployment, commit or push were performed in this increment.
