"""Read-only return/refund prerequisites; never authorize a transfer or a parcel."""

from uuid import UUID, uuid5

from .ledger import digest

NAMESPACE = UUID("1eea77f9-b40d-40eb-b156-71408cc6eca5")
OUTCOMES = {"return_for_refund", "refund_without_return", "keep_without_refund"}


def project(case_view):
    """Consume the authorized, current case view, not request-supplied outcomes.

    This initial T-05 projection deliberately has no mutation, provider, bank or
    stock capability. Later return facts must supersede these pending stages.
    """
    human = case_view["human_decision"]
    agreement = case_view["resolution"]
    source = None
    source_id = None
    outcomes = {}
    blockers = []
    if human:
        source = "human_decision"
        source_id = human["id"]
        outcomes = human["outcomes"]
        if human["state"] != "decision_ready":
            blockers.append(human["state"])
    elif agreement and agreement["state"] == "agreed_pending_execution":
        source = "mutual_agreement"
        source_id = agreement["id"]
        outcomes = {
            item["item_id"]: agreement["outcome"] for item in case_view["items"]
        }
        # A fresh request after agreement prevents silently starting its return.
        if case_view["support_requested"]:
            blockers.append("awaiting_support")
    else:
        blockers.append("outcome_required")
    expected = {item["item_id"] for item in case_view["items"]}
    if source and (
        set(outcomes) != expected or any(v not in OUTCOMES for v in outcomes.values())
    ):
        blockers.append("outcome_scope_review")
    if case_view["financial_review_required"]:
        blockers.append("financial_review_required")
    ready = bool(source and not blockers and expected)
    lines = []
    for item in case_view["items"]:
        outcome = outcomes.get(item["item_id"])
        stage = (
            "awaiting_outcome"
            if not source
            else "outcome_review_pending"
            if not ready
            else "return_arrangements_pending"
            if outcome == "return_for_refund"
            else "refund_processing_pending"
            if outcome == "refund_without_return"
            else "no_refund_agreed"
        )
        lines.append(
            {
                **{
                    key: item[key]
                    for key in (
                        "item_id",
                        "product_name",
                        "variant_name",
                        "quantity",
                        "unit_name",
                    )
                },
                "outcome": outcome if outcome in OUTCOMES else None,
                "stage": stage,
                "return_required": outcome == "return_for_refund" if ready else None,
                "return_delivery_verified_at": None,
                "seller_confirmation_due_at": None,
            }
        )
    version = uuid5(
        NAMESPACE,
        digest(
            {
                "case_id": case_view["id"],
                "source_id": source_id,
                "human_version": human["version"] if human else None,
                "blockers": blockers,
                "items": lines,
            }
        ),
    )
    return {
        "version": str(version),
        "source": source,
        "outcome_ready": ready,
        "blockers": blockers,
        "items": lines,
        "return_instructions_available": False,
        "bank_form_available": False,
        "refund_quote": None,
        "refund_completed": False,
        "funds_released": False,
        "stock_restored": False,
    }
