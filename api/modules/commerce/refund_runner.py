"""External refund effects run after durable fences commit; uncertain means lookup."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid5

from sqlalchemy import select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow

from . import refund_bank, refund_plans
from . import refund_execution as core
from .after_sales_models import RefundOperation, RefundPreparation
from .order_models import CheckoutOrder

TRIGGERS = {"commerce.refund.prepare"}


def conditions(db, order):
    from .deadline_refunds import ensure

    ensure(db, order)
    from fastapi import HTTPException

    from api.v1.app.user.models.user_model import User

    from . import returns
    from .after_sales_settlement import finish_kept, record
    from .dispute_models import DisputeCase

    for case in db.scalars(select(DisputeCase).where(DisputeCase.order_id == order.id)):
        returns.materialize(db, case)
        try:
            with db.begin_nested():
                finish_kept(db, db.get(User, order.buyer_id), order.id, case.id)
        except HTTPException:
            pass
    ensure(db, order)
    for plan in refund_plans.all_sources(db, order):
        if plan["eligible"] and plan["amount_minor"] == 0:
            for line in plan["items"]:
                record(
                    db,
                    order,
                    plan["source_kind"],
                    UUID(plan["source_id"]),
                    line,
                    now=utcnow(),
                )


def cancel_probes(db, order_id):
    from api.infrastructure.jobs.models import PersistedDeadline

    for probe in db.scalars(
        select(PersistedDeadline).where(
            PersistedDeadline.event_type == "commerce.refund.prepare",
            PersistedDeadline.refs["order_id"].astext == str(order_id),
            PersistedDeadline.status == "pending",
        )
    ):
        jobs.cancel_deadline(db, probe.id)


def accept_event(db, event):
    if event.event_type != "commerce.refund.prepare":
        return
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == UUID(event.refs["order_id"]))
        .with_for_update()
    )
    if not order or order.status != "paid":
        return
    conditions(db, order)
    from .store_credit import credit_only_refunds
    credit_only_refunds(db, order)
    from api.modules.buyer_wallet.refunds import prepare as prepare_wallet
    from api.v1.utils.config import settings
    if prepare_wallet(db, order, settings):
        return
    bank = refund_bank.latest(db, order.id, order.buyer_id)
    if (
        not bank
        or bank.state != "confirmed"
        or bank.expires_at <= utcnow()
        or bank.provider not in core.ADAPTERS
    ):
        return
    sources = [
        p
        for p in refund_plans.all_sources(db, order)
        if p["eligible"] and p["amount_minor"]
    ]
    if not sources:
        cancel_probes(db, order.id)
        return
    # This watchdog commits with the inbox receipt, before external processing.
    jobs.schedule(
        db,
        "commerce.refund.prepare",
        {"order_id": order.id},
        utcnow() + timedelta(seconds=60),
    )


def handoff(handler):
    def wrapped(db, event):
        handler(db, event)
        core.enqueue(db, UUID(event.refs["order_id"]), event.id)

    return wrapped


async def prepare_order(factory, order_id):
    with factory.begin() as db:
        order = db.scalar(
            select(CheckoutOrder).where(CheckoutOrder.id == order_id).with_for_update()
        )
        if not order or order.status != "paid":
            return
        core.expire_unconfirmed(db, order.id)
        conditions(db, order)
        from .store_credit import credit_only_refunds
        credit_only_refunds(db, order)
        from api.modules.buyer_wallet.refunds import prepare as prepare_wallet
        from api.v1.utils.config import settings
        if prepare_wallet(db, order, settings):
            return
        bank = refund_bank.latest(db, order.id, order.buyer_id)
        if not bank or bank.state != "confirmed" or bank.expires_at <= utcnow():
            return
        adapter = core.ADAPTERS.get(bank.provider)
        if not adapter or adapter.provider != bank.provider:
            return
        sources = [
            p
            for p in refund_plans.all_sources(db, order)
            if p["eligible"]
            and p["amount_minor"]
            and not db.scalar(
                select(RefundOperation.id).where(
                    RefundOperation.source_kind == p["source_kind"],
                    RefundOperation.source_id == UUID(p["source_id"]),
                    RefundOperation.state != "cancelled",
                )
            )
        ]
        sources.sort(key=lambda p: (p["source_kind"], p["source_id"]))
        work = db.get(RefundPreparation, order.id)
        fingerprint = core.ledger.digest(
            [
                str(bank.id),
                [(p["source_kind"], p["source_id"], p["version"]) for p in sources],
            ]
        )
        if not sources:
            cancel_probes(db, order.id)
            return
        if work is None:
            work = RefundPreparation(
                order_id=order.id, generation=fingerprint, attempts=0, state="pending"
            )
            db.add(work)
        elif work.generation != fingerprint:
            work.generation = fingerprint
            work.attempts = 0
            work.state = "pending"
        if work.state == "needs_review" or work.attempts >= 5:
            return
        work.attempts += 1
        # A probe is committed BEFORE external quote I/O. A crash never loses work.
        deadline = jobs.schedule(
            db,
            "commerce.refund.prepare",
            {"order_id": order.id},
            utcnow() + timedelta(seconds=min(300, 30 * 2 ** (work.attempts - 1))),
        )
        probe = deadline.id
        bank_id = bank.id
    failed = False
    has_more = len(sources) > 5
    for plan in sources[:5]:
        try:
            reference = str(uuid5(core.NAMESPACE, plan["version"] + str(bank_id)))
            quote = await asyncio.wait_for(adapter.quote(plan, reference), timeout=10)
            with factory.begin() as db:
                core.prepare(
                    db,
                    order_id,
                    bank_id,
                    plan["source_kind"],
                    UUID(plan["source_id"]),
                    quote,
                    uuid5(core.NAMESPACE, reference + quote.evidence_reference),
                )
        except Exception:
            failed = True
    with factory.begin() as db:
        work = db.get(RefundPreparation, order_id)
        if not work or work.generation != fingerprint:
            return
        work.state = (
            "needs_review"
            if failed and work.attempts >= 5
            else "pending"
            if failed
            else "completed"
        )
        if not failed and not has_more:
            jobs.cancel_deadline(db, probe)


async def execute(factory, ident, *, lookup_only=False):
    with factory.begin() as db:
        order, row = core.locked(db, ident)
        adapter = core.ADAPTERS.get(row.provider)
        if not adapter or adapter.provider != row.provider:
            return core.dto(row)
        request = None
        do_submit = False
        if row.state == "prepared" and not lookup_only:
            try:
                request = core.claim(db, ident)
                do_submit = request is not None
            except Exception:
                row.state = "needs_review"
                db.flush()
                return core.dto(row)
        if request is None:
            if row.state not in {"submitting", "unknown", "pending"}:
                return core.dto(row)
            if row.recovery_attempts >= 8 + min(row.review_generation, 3) * 4:
                row.state = "needs_review"
                db.flush()
                return core.dto(row)
            row.recovery_attempts += 1
            token = refund_bank.secret(db.get(core.RefundBank, row.bank_id))[
                "beneficiary_token"
            ]
            request = core.Submission(
                row.provider, row.reference, row.amount_minor, row.fee_minor, token, row.buyer_withdrawal_fee_minor
            )
        # The recovery deadline exists even if the process dies outside this block.
        if row.state != "submitting" or lookup_only:
            jobs.schedule(
                db,
                "commerce.refund.recover",
                {"refund_id": row.id},
                utcnow() + timedelta(seconds=60),
            )
    try:
        # fresh claim is tracked separately from the state; state alone never
        # authorizes replaying an outbound financial operation.
        fact = await asyncio.wait_for(
            adapter.submit(request) if do_submit else adapter.lookup(request.reference),
            timeout=10,
        )
        with factory.begin() as db:
            if fact is None:
                _, row = core.locked(db, ident)
                row.state = "unknown"
                db.flush()
                return core.dto(row)
            return core.observe(db, ident, fact)
    except Exception:
        with factory.begin() as db:
            _, row = core.locked(db, ident)
            if row.state in {"submitting", "unknown", "pending"}:
                row.state = "unknown"
            db.flush()
            return core.dto(row)


async def process_event(factory, event_id):
    from api.infrastructure.jobs.models import OutboxEvent

    with factory() as db:
        event = db.get(OutboxEvent, event_id)
        if not event:
            return
        kind = event.event_type
        refs = dict(event.refs)
    if kind in TRIGGERS:
        await prepare_order(factory, UUID(refs["order_id"]))
    elif kind in {"commerce.refund.execute", "commerce.refund.recover"}:
        await execute(
            factory,
            UUID(refs["refund_id"]),
            lookup_only=kind == "commerce.refund.recover",
        )
