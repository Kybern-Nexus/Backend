"""Recoverable external inference followed by one fenced database reply/action."""

from datetime import timedelta
from time import perf_counter
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure.jobs.models import OutboxEvent
from api.infrastructure.telemetry import observe, span
from api.modules.conversations import service as conversations
from api.modules.conversations.models import Conversation, NegotiationSession
from api.modules.offers import service as offers
from api.modules.offers.schemas import Issue
from api.modules.pricepal.schemas import Evaluate
from api.modules.pricepal.service import decide
from api.v1.utils.config import settings

from . import budget, context, queue, responses
from .adapter import Disabled
from .contracts import Proposal
from .models import Invocation, RouteRun, Turn
from .orchestration import interpret_turn
from .provider import configured_adapter, configured_limits, create_model_client


def command(message_id, purpose):
    return uuid5(NAMESPACE_URL, f"martsplaza:pricepal:{purpose}:{message_id}")


def locked_turn(db, message_id):
    return db.scalar(
        select(Turn)
        .where(Turn.message_id == message_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def discard(db, message_id):
    turn = locked_turn(db, message_id)
    if not turn:
        return "missing"
    if turn.state == "queued":
        turn.state = "discarded"
        queue.cancel_recovery(db, turn)
    return turn.state


def check_queue_fence(prepared, turn):
    if (
        prepared.buyer_id != turn.buyer_id
        or prepared.negotiation_id != turn.negotiation_id
        or prepared.epoch != turn.queued_epoch
        or prepared.message_version != turn.queued_activity
    ):
        raise HTTPException(409, "Conversation changed")


def prepare_reply(db, turn, status, prepared):
    actor = SimpleNamespace(id=turn.buyer_id)
    check_queue_fence(prepared, turn)
    if status != "interpreted":
        return prepared, responses.unavailable(), {"kind": "unavailable"}
    invocation = db.get(RouteRun, turn.message_id) or db.get(
        Invocation, turn.message_id
    )
    if (
        not invocation
        or invocation.state != "interpreted"
        or invocation.fence != budget.fence(prepared)
    ):
        raise HTTPException(409, "Interpretation changed")
    proposal = Proposal.model_validate(invocation.result["proposal"])
    text, action = act(db, actor, prepared, proposal)
    if invocation.result.get("expression"):
        from .expression import restore

        text = restore(prepared, invocation.result["expression"], text)
    return prepared, text, action


def act(db, actor, prepared, proposal):
    neg = db.get(NegotiationSession, prepared.negotiation_id)
    public = prepared.context
    current = public.current_offer
    offer_id = str(prepared.offer_marker[0]) if current else None
    if proposal.next_step == "clarify":
        return responses.clarification(public, proposal.clarification), {
            "kind": "clarify",
            "clarification": proposal.clarification,
            "pending_offer_minor": proposal.pending_offer_minor,
            "product_version": prepared.product_version,
            "variant_version": prepared.variant_version,
        }
    if proposal.next_step == "answer_product":
        # Re-check exact current public evidence across product, fulfilment, variants & returns.
        excerpt = proposal.public_excerpt
        searchable = "\n".join(
            part
            for part in (
                public.product_description,
                getattr(public, "store_fulfilment", ""),
                getattr(public, "available_variants", ""),
                getattr(public, "available_stock", ""),
                getattr(public, "return_policy_summary", ""),
            )
            if part
        )
        if excerpt and (excerpt in searchable or excerpt.lower() in searchable.lower()):
            return responses.product_answer(excerpt), {"kind": "continue"}
        return responses.clarification(public, "describe_request"), {"kind": "clarify"}
    if proposal.next_step == "explain_offer":
        if current:
            return (
                f"The current offer is {responses.money(current.total_minor)} for {responses.selection(public)}. "
                "You can suggest another amount or ask the seller to continue. "
                "The offer is still available; no deal has been accepted."
            ), {"kind": "explain"}
        return (
            "There is no current offer for this selection yet. You can suggest an amount "
            "or ask about the product. No deal has been accepted."
        ), {"kind": "explain"}
    if proposal.next_step == "ask_wait_consent":
        return (
            "The seller will need to review your request. Would you like to wait for them? "
            "Use Request seller review below if you agree. No review has been requested yet."
        ), {"kind": "ask_wait"}
    if proposal.next_step == "prepare_summary":
        if not current:
            return (
                "There isn’t a current offer to confirm yet. Would you like an offer for this selection?",
                {"kind": "clarify"},
            )
        return (
            f"You can review the deal summary for {responses.money(current.total_minor)} below. "
            "Check the conditions before confirming. No deal has been accepted yet."
        ), {"kind": "summary", "offer_id": offer_id}
    if proposal.next_step != "evaluate_price":
        if public.history:
            if current:
                return (
                    f"I hear you — right now my offer is {responses.money(current.total_minor)} for "
                    f"{responses.selection(public)}. What amount works closer to your budget, or is there "
                    "anything else you'd like to check about stock, options, or delivery?"
                ), {"kind": "continue"}
            if public.listed_total_minor:
                return (
                    f"Got it — {responses.selection(public)} is listed at {responses.money(public.listed_total_minor)}. "
                    "Drop an amount you have in mind or ask me anything about stock, options, or delivery!"
                ), {"kind": "continue"}
        return (
            f"Hi! I’m Marts for {public.store_name}. Feel free to drop your best offer for "
            f"{responses.selection(public)}, or ask me anything about the item, options, or delivery!",
            {"kind": "continue"},
        )
    bid = proposal.bid_total_minor
    if (
        bid is not None
        and public.listed_total_minor
        and bid > public.listed_total_minor
    ):
        text = (
            f"Your offer of {responses.money(bid)} is above the listed total of "
            f"{responses.money(public.listed_total_minor)} for {responses.selection(public)}. "
            "Was that intentional, or did you mean a different amount or quantity?"
        )
        if current and current.total_minor < public.listed_total_minor:
            text += f" Your current offer of {responses.money(current.total_minor)} is still available."
        return text, {"kind": "clarify"}
    # Existing seller commitments remain usable even below today's engine floor.
    # A new interpretation must never replace a valid lower offer with a higher one.
    if current and (bid is None or bid >= current.total_minor):
        return responses.offer(public, current.total_minor, existing=True), {
            "kind": "offer",
            "offer_id": offer_id,
        }
    result = decide(
        db,
        actor,
        neg.id,
        Evaluate(
            client_id=command(prepared.message_id, "decision"),
            expected_epoch=neg.epoch,
            policy_token=prepared.policy_token,
            bid_total_minor=bid,
            ready_if_approved=False,
            consent_to_wait=False,
        ),
    )
    # P2: Find a cheaper in-stock active variant when buyer's offer is below the store's counter/floor
    def find_cheaper_variant(target_minor):
        if target_minor is None:
            return None
        from api.modules.catalog.models import CatalogProduct, CatalogVariant
        from api.modules.catalog import service as catalog

        prod = db.get(CatalogProduct, neg.product_id)
        if not prod:
            return None
        others = list(
            db.scalars(
                select(CatalogVariant).where(
                    CatalogVariant.product_id == neg.product_id,
                    CatalogVariant.id != neg.variant_id,
                    CatalogVariant.active.is_(True),
                    CatalogVariant.on_hand_base > CatalogVariant.reserved_base,
                )
            )
        )
        best = None
        for vr in others:
            v_asking, _ = catalog.effective(prod, vr)
            if v_asking < target_minor and (
                best is None or v_asking < best["asking_price_minor"]
            ):
                v_name = " · ".join(vr.attributes.values()) or vr.sku or "Another option"
                best = {
                    "id": str(vr.id),
                    "name": v_name,
                    "asking_price_minor": v_asking,
                }
        return best

    decision = result["decision"]
    if decision["action"] in {"ask_readiness", "ask_wait"}:
        alt = find_cheaper_variant(public.listed_total_minor)
        text = (
            "That’s below what I can approve automatically, so the seller would need to review it. "
            "If the seller says yes, are you ready to buy? Tap the button below to request seller review."
        )
        if alt:
            text += (
                f" Alternatively, {alt['name']} is available right now at "
                f"{responses.money(alt['asking_price_minor'])}."
            )
        return text, {
            "kind": "confirm_readiness",
            **({"suggested_variant": alt} if alt else {}),
        }
    if current and decision["total_minor"] >= current.total_minor:
        alt = find_cheaper_variant(current.total_minor) if bid is not None and bid < current.total_minor else None
        return responses.offer(public, current.total_minor, existing=True, alt_variant=alt), {
            "kind": "offer",
            "offer_id": offer_id,
            **({"suggested_variant": alt} if alt else {}),
        }
    issued = offers.issue(
        db,
        actor,
        neg.id,
        Issue(
            client_id=command(prepared.message_id, "offer"),
            expected_epoch=result["epoch"],
            decision_id=UUID(result["decision_id"]),
        ),
    )
    alt = find_cheaper_variant(issued["total_minor"]) if bid is not None and bid < issued["total_minor"] else None
    return responses.offer(public, issued["total_minor"], decision["reasons"], alt_variant=alt), {
        "kind": "offer",
        "offer_id": issued["id"],
        **({"suggested_variant": alt} if alt else {}),
    }


def commit_reply(factory, message_id, *, status):
    with factory.begin() as db:
        turn = db.get(Turn, message_id)
        if not turn or turn.state != "queued":
            return turn.state if turn else "missing"
        if status == "discarded":
            return discard(db, message_id)
        try:
            # Roll back partial decision/offer changes if an authority check fails
            # later in the same attempt. Only the discard marker survives.
            with db.begin_nested():
                prepared = context.prepare(
                    db,
                    SimpleNamespace(id=turn.buyer_id),
                    turn.negotiation_id,
                    message_id,
                )
                # Canonical order: buyer/business locks, then fresh turn lock.
                # A dispatcher precheck must never lock these in reverse order.
                turn = locked_turn(db, message_id)
                if not turn or turn.state != "queued":
                    return turn.state if turn else "missing"
                prepared, text, action = prepare_reply(db, turn, status, prepared)
        except HTTPException:
            # Nested rollback releases business locks before taking a terminal
            # state-only lock. Never overwrite another worker's completed reply.
            return discard(db, message_id)
        conv = db.get(Conversation, prepared.conversation_id)
        from api.v1.app.store.models.store_model import Store

        store = db.get(Store, prepared.store_id)
        reply = conversations.append(
            db,
            conv,
            store.owner_id,
            "pricepal",
            text,
            client_id=command(message_id, "reply"),
            negotiation_id=prepared.negotiation_id,
        )
        turn.response_message_id, turn.action = reply.id, action
        turn.state = "replied" if status == "interpreted" else "unavailable"
        queue.cancel_recovery(db, turn)
        return turn.state


async def process_event(factory, event_id, *, model=None, limits=None):
    with factory.begin() as db:
        event = db.get(OutboxEvent, event_id)
        if (
            not event
            or event.event_type not in {"dialogue.respond", "dialogue.recover"}
            or event.status != "completed"
        ):
            return None
        parent = event.traceparent
    started, outcome = perf_counter(), "failed"
    try:
        with span("dialogue.turn", parent=parent):
            result = await process_ready(factory, event_id, model=model, limits=limits)
        outcome = {
            "replied": "completed",
            "pending": "pending",
            "missing": "missing",
        }.get(result, "failed")
        return result
    finally:
        observe("dialogue.turn", outcome, perf_counter() - started)


async def process_ready(factory, event_id, *, model=None, limits=None):
    with factory.begin() as db:
        event = db.get(OutboxEvent, event_id)
        if (
            not event
            or event.event_type not in {"dialogue.respond", "dialogue.recover"}
            or event.status != "completed"
        ):
            return None
        message_id = UUID(event.refs["message_id"])
        turn = db.get(Turn, message_id)
        if not turn or turn.state != "queued":
            return turn.state if turn else "missing"
        buyer_id, negotiation_id = turn.buyer_id, turn.negotiation_id
        # Validate original queue fence before spending any provider budget.
        try:
            with db.begin_nested():
                prepared = context.prepare(
                    db, SimpleNamespace(id=buyer_id), negotiation_id, message_id
                )
                turn = locked_turn(db, message_id)
                if not turn or turn.state != "queued":
                    return turn.state if turn else "missing"
                check_queue_fence(prepared, turn)
        except HTTPException:
            return discard(db, message_id)
    from api.modules.conversations.realtime import publish_async

    await publish_async(prepared.conversation_id, "marts.typing")
    try:
        if model is None:
            try:
                client = create_model_client(settings)
            except (OSError, ValueError):
                from .observability import failure

                failure("configuration", "client_configuration")
                return commit_reply(factory, message_id, status="unavailable")
            async with client:
                selected = (
                    configured_adapter(settings, client)
                    if queue.enabled()
                    else Disabled()
                )
                result = await interpret_turn(
                    factory,
                    buyer_id=buyer_id,
                    negotiation_id=negotiation_id,
                    message_id=message_id,
                    model=selected,
                    limits=configured_limits(settings),
                    timeout_seconds=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS,
                )
        else:
            result = await interpret_turn(
                factory,
                buyer_id=buyer_id,
                negotiation_id=negotiation_id,
                message_id=message_id,
                model=model,
                limits=limits,
                timeout_seconds=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS,
            )
    except HTTPException:
        return commit_reply(factory, message_id, status="discarded")
    if result["status"] == "pending":
        with factory.begin() as db:
            turn = db.get(Turn, message_id, with_for_update=True)
            invocation = db.get(RouteRun, message_id) or db.get(Invocation, message_id)
            if turn and turn.state == "queued":
                queue.recovery(db, turn, invocation.deadline_at + timedelta(seconds=5))
        return "pending"
    outcome_state = commit_reply(factory, message_id, status=result["status"])
    await publish_async(prepared.conversation_id, "thread.updated")
    if outcome_state == "replied":
        try:
            from api.modules.conversations import participants
            from api.modules.notifications.mobile_push import send_expo_push

            with factory.begin() as db:
                buyer_uid = participants.account_id(db, buyer_id)
                if buyer_uid:
                    send_expo_push(
                        db,
                        buyer_uid,
                        title=f"Marts · {prepared.context.store_name}",
                        body="Marts replied to your negotiation. Tap to view.",
                        data={
                            "conversation_id": str(prepared.conversation_id),
                            "role": "buyer",
                        },
                    )
        except Exception:
            outcome_state = outcome_state
    return outcome_state
