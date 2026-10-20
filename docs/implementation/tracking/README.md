# Maintaining the implementation tracker

`work-items.json` is the authoritative progress register. `../status.md` is generated.
Neither requires an application code scan to see what is planned, ready, blocked,
implemented or verified. The generator only reads these records and linked specs.

## Update after every implementation slice

1. Select a ready task; set its owner, `in_progress`, and the dashboard's
   `current_focus`. Resolve relevant decisions when they are genuinely settled.
2. As deliverables land, record implementation references, next action and each
   acceptance result. Do not claim verification from code presence alone.
3. Save a real verification report containing scope, source revision/working-tree
   snapshot, environment, commands, results and relevant artifact references.
4. Add the report to the `evidence` list, link it to its task, and attach passing
   evidence to each passed acceptance item and the task's `evidence_refs`.
5. Mark `verified` only with completed prerequisites/decisions, all acceptance
   items passed, an owner, implementation references and actual evidence.
6. Update `last_updated`, then regenerate and check:

```sh
.venv/bin/python scripts/update_implementation_tracker.py --write
.venv/bin/python scripts/update_implementation_tracker.py --check
```

Run from the backend repo. These commands do not start containers, run tests,
execute stored command strings, read `.env`, deploy, or contact providers.

## Status meanings

| State | Meaning |
| --- | --- |
| planned | No accepted implementation completion under the new baseline |
| in_progress | Actively being implemented |
| blocked | An explicit blocker is recorded |
| implemented | Code/deliverable exists; acceptance verification is incomplete |
| verified | All acceptance evidence and prerequisites satisfy completion rules |
| deferred | Explicitly not part of current work; cannot unblock dependants |

Readiness is computed separately. A planned task can be ready, waiting for work
prerequisites, waiting for a decision, or both. Missing prerequisites are not hidden
by a manually chosen status. Independent eligible tasks need not wait for every
other task in the same phase.

## Evidence record fields

Each evidence record includes:

- `id`: stable reference such as `E-F-02-001`.
- `task_id`: the exact task it verifies.
- `recorded_at`: actual verification time, with timezone.
- `revision`: source commit or reproducible working-tree snapshot; never invent a SHA.
- `environment`: isolated environment identifier/config version without secrets.
- `commands`: exact commands executed; stored as data, never executed by the tracker.
- `result`: `passed` or `failed`, with details in the report.
- `report_paths`: existing backend-relative report files, which may link separately
  access-controlled artifacts without embedding sensitive evidence in Git.

A report should identify which acceptance items/scenarios were exercised and what
was not verified. Baseline historical reports are not substitutes for the new
feature's tests. Do not reuse another task's evidence by changing only the ID.
A source revision does not prove production deployment; deployment evidence is
separate. Product/financial/legal approval remains attributable to the right owner.

Task `implementation_refs` should identify reviewed repository paths and/or exact
PR/commit references. Owners may be the responsible implementer; operational
on-call/legal/provider sign-off cannot be assigned to an unspecified coding agent.
Role placeholders remain unassigned until a real owner accepts them.

## Decisions and gates

A decision is `open` or `resolved`. Resolution records an accountable owner and
actual rationale/selected capability. Engineering decisions may be made during
implementation within agreed scope; commercial, product or external capability
choices require the corresponding authority/evidence.

G-01–G-08 remain a separate release register. Non-pending gate states require an
owner and evidence references. Risk acceptance additionally needs its scope,
mitigation, accountable reviewer and expiry. A critical unresolved security finding
cannot be waived merely by changing JSON. Current task counts do not authorize a
production launch.

## Validation and limitations

Validation rejects duplicate IDs, unknown requirements/scenarios, missing planned
coverage, unknown prerequisites, dependency cycles, acceptance checklist mismatch,
invalid/misattributed evidence, and unsupported completion states. `--check` also
rejects a generated dashboard that no longer matches the source.

Mapping requirement prefixes or scenario families is **planned traceability**,
not automatic proof that every referenced requirement is delivered when one task
passes. Critical scenarios need explicit outcome evidence. Conditional scenarios
(such as sponsorship if enabled) do not silently add unapproved launch features.

Reviewers still assess report truth, test quality, implementation correctness and
risk. Keep an append-only progress history in `history.md`: changed task/decision,
previous/new state, reason, evidence and next action. If later changes invalidate
verification, record the reason and move affected work back to an honest state;
refresh downstream/release evidence as required.

No raw tokens, credentials, banking details, private conversation contents or
unrestricted security reports belong in these files.
