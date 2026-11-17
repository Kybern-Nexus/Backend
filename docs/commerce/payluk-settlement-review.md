# Assigned Payluk settlement review

Status: 17 November 2026. This extends the existing support work queue, not
provider refund, withdrawal or release execution.

The staging reconciliation sweep now finds canonically verified adverse outcomes
for existing test-account payment bindings. It opens one financial review case
per attempt and links each source verification once. Repeated sweeps and delivery
replays do not duplicate the case or its source event. Historical projected
outcomes are included; unbound provider resources are excluded. Credential scope,
merchant and environment must match the existing binding. Indexed metadata is
rechecked against authenticated encrypted canonical evidence before case creation.

Already-applied payments also create cases. This does not undo receipts,
inventory, shipments or accounting, or establish bank refund completion. A case
hold records a local review obligation; it is not a remote freeze at Payluk.
Capture safety fences remain in force and staff cannot clear them manually.

## Operator procedure

1. Deploy migration `c03f20261117f` and the updated API, worker and dispatcher.
   Complete any pending historical projection backfill described in
   [settlement safety](payluk-settlement-safety.md).
2. Keep staging reconciliation enabled. Its periodic sweep creates settlement
   cases in bounded batches without making extra provider requests for case creation.
3. Use the existing trusted `scripts/support_staff.py sync` command with an
   accountable `--operator-ref` to add new financial cases to the work queue.
   `queue` lists public `SW-` references and named stores.
4. Invite verified staff with `finance.reconcile`, complete their MFA enrollment,
   and use `assign-work --email ... --work-reference SW-... --operator-ref ...`.
   Do not paste internal database identifiers into the product UI.
5. Staff sign in at `/support`, verify current-session MFA and open their assigned
   work. The existing financial-review panel shows the public order reference,
   original checkout total and linked provider evidence. Bank refund amount and
   completion are explicitly unverified.
6. Available decisions acknowledge review, request evidence, link an existing
   canonical verification or keep the case held. Commands use revision checks,
   exact retry identity and an audit trail. A request records a need for evidence;
   it does not send a message to Payluk.

Unassigned staff, expired MFA, missing permissions and self-dealing are rejected.
The order buyer and current store owner cannot review their own settlement case.
Only canonical evidence already linked to this case may be recorded. No raw
provider payloads, bank details, secrets or technical identifiers are displayed.

## Still pending

The signed-outcome sweep is supplemented by opt-in [canonical escrow monitoring](payluk-settlement-polling.md). It catches escrow changes without another webhook; the same workflow now also independently checks the original buyer transaction for reversals. Bank-credit
correlation, net refund amounts, partial/item-level semantics, release timing and
provider policy acceptance remain pending. Staff cannot resolve a refund, clear
a capture fence, retry a provider write or move money through these controls.
Buyer payments remain disabled. Populated settlement review history prevents a
schema downgrade that would discard support for those cases.
