"""Local authoritative quantity coverage; no provider approval or refund execution."""

from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid5

from sqlalchemy import select

from .ledger import digest

NAMESPACE = UUID("fd31a379-5ac9-4153-bd13-c700348d6497")


class LocalCoverage:
    def read(self, db, item, *, now):
        from . import cancellations, disputes, human_decisions, receipts
        from .after_sales_models import RefundOperation
        from .after_sales_settlement import (
            retired,
            settled_source,
        )
        from .after_sales_settlement import (
            rows as settlement_rows,
        )
        from .cancellation_models import (
            CancellationDecision,
            CancellationItem,
            RequestCancellation,
        )
        from .dispute_models import DisputeCase, DisputeEntry, DisputeItem
        from .item_release import Coverage
        from .ledger_models import LedgerJournal
        from .order_models import CheckoutOrder
        from .receipt_models import ReceiptConfirmation, ReceiptItem
        from .retention_models import RetentionAcceptance

        order = db.get(CheckoutOrder, item.order_id)
        proof = receipts.receipt_evidence(db, order.id)
        ids = [str(item.id), str(order.id), order.status]
        times = [item.created_at]
        timeline = []
        blocked = cancellations.held_quantity(db, item.id) + disputes.held_quantity(
            db, item.id
        )
        blocked += retired(db, item.id, excluding_cancellations=True)
        for fact in settlement_rows(db, item.id):
            ids.append(str(fact.id))
            times.append(fact.settled_at)
        requests = list(
            db.scalars(
                select(RequestCancellation)
                .join(
                    CancellationItem,
                    CancellationItem.request_id == RequestCancellation.id,
                )
                .where(CancellationItem.item_id == item.id)
            )
        )
        for request in requests:
            state = cancellations.view(db, request, now=now)
            ids.append([str(request.id), state["state"]])
            times.append(request.requested_at)
            if state["state"] != "deal_accepted":
                selected = db.get(CancellationItem, (request.id, item.id))
                timeline.append(
                    (request.requested_at, 1, selected.quantity, str(request.id))
                )
            if request.wait_until is not None and now >= request.wait_until:
                times.append(request.wait_until)
            for d in db.scalars(
                select(CancellationDecision).where(
                    CancellationDecision.request_id == request.id
                )
            ):
                ids.append(str(d.id))
                times.append(d.occurred_at)
        for case in db.scalars(
            select(DisputeCase)
            .join(DisputeItem, DisputeItem.case_id == DisputeCase.id)
            .where(DisputeItem.item_id == item.id)
        ):
            ids.append([str(case.id), disputes.state(db, case, now)])
            selected = db.get(DisputeItem, (case.id, item.id))
            timeline.append((case.opened_at, 1, selected.quantity, str(case.id)))
            fact = settled_source(db, "dispute", case.id, item.id)
            if fact and fact.outcome == "kept":
                timeline.append((fact.settled_at, 2, selected.quantity, str(case.id)))
            for e in db.scalars(
                select(DisputeEntry)
                .where(DisputeEntry.case_id == case.id)
                .order_by(DisputeEntry.sequence)
            ):
                ids.append(str(e.id))
                times.append(e.occurred_at)
            for e in human_decisions.events(db, case.id):
                ids.append(str(e.id))
                times.append(e.occurred_at)
                if e.review_until and now >= e.review_until:
                    times.append(e.review_until)
        # Case funds stay held through T-05's verified settlement outcome. Human
        # readiness or a mutual agreement alone never silently closes a money hold.
        for agreed in db.scalars(
            select(RetentionAcceptance).where(
                RetentionAcceptance.terms["item_ids"].contains([str(item.id)])
            )
        ):
            ids.append(str(agreed.id))
            times.append(agreed.accepted_at)
            if not settled_source(db, "revised_price", agreed.id, item.id):
                blocked = item.quantity
        for confirmation, line in db.execute(
            select(ReceiptConfirmation, ReceiptItem)
            .join(ReceiptItem, ReceiptItem.receipt_id == ReceiptConfirmation.id)
            .where(ReceiptItem.item_id == item.id)
        ):
            ids.append(str(confirmation.id))
            times.append(confirmation.confirmed_at)
            timeline.append(
                (confirmation.confirmed_at, 0, line.quantity, str(confirmation.id))
            )
        handed = item.quantity
        if proof:
            ids.append([str(proof.id), proof.data])
            times.append(proof.occurred_at)
            handed = (
                Decimal(
                    proof.data.get("item_quantities", {}).get(
                        str(item.id), str(item.quantity)
                    )
                )
                if str(item.id) in proof.data.get("item_ids", [])
                else Decimal(0)
            )
            ids.append(
                ["release_window_elapsed", now >= proof.occurred_at + timedelta(days=3)]
            )
            if now >= proof.occurred_at + timedelta(days=3):
                times.append(proof.occurred_at + timedelta(days=3))
        eligible = max(Decimal(0), min(handed, item.quantity - blocked))
        confirmed = Decimal(0)
        reductions = {}
        for _, kind, quantity, ident in sorted(timeline, key=lambda e: (e[0], e[1])):
            if kind == 0:
                confirmed += quantity
            elif kind == 1:
                reductions[ident] = min(confirmed, quantity)
                confirmed = max(Decimal(0), confirmed - quantity)
            else:
                confirmed += reductions.get(ident, Decimal(0))
        confirmed = min(eligible, confirmed)
        refunds = list(
            db.scalars(
                select(LedgerJournal).where(
                    LedgerJournal.order_id == order.id, LedgerJournal.kind == "refund"
                )
            )
        )
        ids.extend(str(x.id) for x in refunds)
        unknown_refunds = [
            j
            for j in refunds
            if not j.provenance.get("refund_id")
            or not db.scalar(
                select(RefundOperation.id).where(
                    RefundOperation.id == UUID(j.provenance["refund_id"]),
                    RefundOperation.bank_paid_at.is_not(None),
                )
            )
        ]
        complete = (
            not unknown_refunds
            and 0 <= blocked <= item.quantity
            and 0 <= handed <= item.quantity
            and max(times) <= now
        )
        return Coverage(
            item_id=item.id,
            store_id=order.store_id,
            version=uuid5(NAMESPACE, digest(sorted(ids, key=digest))),
            observed_at=max(times),
            confirmed_releasable=confirmed,
            deadline_releasable=eligible,
            complete=complete,
        )
