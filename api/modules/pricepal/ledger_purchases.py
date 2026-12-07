"""Bounded store-private eligibility from authoritative local commerce evidence.

Payment alone never proves completion. Missing, legacy or unsettled evidence
keeps the entire lifetime aggregate unknown rather than reporting a partial zero.
"""

from sqlalchemy import inspect, select

from api.modules.commerce.ledger_models import LedgerJournal
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt, PaymentRecovery

from .purchases import PurchaseHistory


class LedgerPurchaseHistorySource:
    def funded_candidates(self, db, scope, *, limit=1000):
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Use bounded local purchase evidence")
        open_recovery = (
            select(PaymentRecovery.attempt_id)
            .join(PaymentAttempt, PaymentAttempt.id == PaymentRecovery.attempt_id)
            .where(
                PaymentAttempt.order_id == CheckoutOrder.id,
                PaymentRecovery.state == "open",
            )
            .correlate(CheckoutOrder)
            .exists()
        )
        return list(
            db.scalars(
                select(LedgerJournal.attempt_id)
                .join(PaymentAttempt, PaymentAttempt.id == LedgerJournal.attempt_id)
                .join(CheckoutOrder, CheckoutOrder.id == LedgerJournal.order_id)
                .where(
                    LedgerJournal.kind == "sale_allocation",
                    PaymentAttempt.state == "confirmed",
                    CheckoutOrder.status == "paid",
                    CheckoutOrder.store_id == scope.store_id,
                    CheckoutOrder.buyer_id == scope.buyer_id,
                    ~open_recovery,
                )
                .order_by(LedgerJournal.effective_at, LedgerJournal.id)
                .limit(limit)
            )
        )

    def read(self, db, scope, *, as_of):
        from sqlalchemy import or_

        from api.modules.commerce.after_sales_models import (
            AfterSaleSettlement,
            RefundOperation,
        )
        from api.modules.commerce.after_sales_settlement import retired
        from api.modules.commerce.coverage import LocalCoverage
        from api.modules.commerce.dispute_models import DisputeCase, DisputeItem
        from api.modules.commerce.ledger import digest
        from api.modules.commerce.ledger_models import LedgerItem
        from api.modules.commerce.shipments import paid_scope
        from api.v1.app.cart.models.order_model import Order as LegacyOrder
        from api.v1.app.store.models.store_model import Store
        from api.v1.app.user.models.user_model import User

        unknown = PurchaseHistory(scope=scope, observed_at=as_of)
        user = db.get(User, scope.buyer_id)
        store = db.get(Store, scope.store_id)
        if (
            not user
            or not user.email_verified
            or not user.is_active
            or user.deleted_at
            or not store
        ):
            return unknown
        # Legacy JSON order items are not verified modern fulfilment evidence.
        # Unscoped legacy orders cannot establish a complete store-local history.
        if inspect(db.connection()).has_table(LegacyOrder.__tablename__) and db.scalar(
            select(LegacyOrder.order_id)
            .where(
                LegacyOrder.user_id == scope.buyer_id,
                or_(
                    LegacyOrder.seller_id == store.owner_id,
                    LegacyOrder.seller_id.is_(None),
                ),
            )
            .limit(1)
        ):
            return unknown
        orders = list(
            db.scalars(
                select(CheckoutOrder)
                .where(
                    CheckoutOrder.store_id == scope.store_id,
                    CheckoutOrder.buyer_id == scope.buyer_id,
                    CheckoutOrder.status.in_(
                        ["paid", "refunded", "refund_required", "payment_pending"]
                    ),
                )
                .order_by(CheckoutOrder.id)
                .limit(self.MAX_ORDERS + 1)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
        )
        if len(orders) > self.MAX_ORDERS:
            return unknown
        provenance = []
        completed = 0
        remaining_items = self.MAX_ITEMS
        for order in orders:
            if order.status != "paid" or order.created_at > as_of:
                return unknown
            allocations = list(
                db.scalars(
                    select(LedgerJournal)
                    .join(
                        PaymentAttempt,
                        PaymentAttempt.id == LedgerJournal.attempt_id,
                    )
                    .where(
                        LedgerJournal.order_id == order.id,
                        LedgerJournal.kind == "sale_allocation",
                        LedgerJournal.sealed.is_(True),
                        LedgerJournal.effective_at <= as_of,
                        PaymentAttempt.order_id == order.id,
                        PaymentAttempt.state == "confirmed",
                    )
                    .limit(2)
                )
            )
            recovery = db.scalar(
                select(PaymentRecovery.attempt_id)
                .join(
                    PaymentAttempt,
                    PaymentAttempt.id == PaymentRecovery.attempt_id,
                )
                .where(
                    PaymentAttempt.order_id == order.id, PaymentRecovery.state == "open"
                )
                .limit(1)
            )
            if len(allocations) != 1 or recovery or paid_scope(db, order) is None:
                return unknown
            allocation = allocations[0]
            items = list(
                db.scalars(
                    select(LedgerItem)
                    .where(
                        LedgerItem.order_id == order.id,
                    )
                    .order_by(LedgerItem.id)
                    .limit(remaining_items + 1)
                )
            )
            if (
                not items
                or len(items) > remaining_items
                or any(i.attempt_id != allocation.attempt_id for i in items)
            ):
                return unknown
            remaining_items -= len(items)
            unresolved = db.scalar(
                select(DisputeItem.item_id)
                .join(
                    DisputeCase,
                    DisputeCase.id == DisputeItem.case_id,
                )
                .where(
                    DisputeCase.order_id == order.id,
                    ~select(AfterSaleSettlement.id)
                    .where(
                        AfterSaleSettlement.source_kind == "dispute",
                        AfterSaleSettlement.source_id == DisputeItem.case_id,
                        AfterSaleSettlement.item_id == DisputeItem.item_id,
                    )
                    .exists(),
                )
                .limit(1)
            )
            operations = list(
                db.scalars(
                    select(RefundOperation)
                    .where(
                        RefundOperation.order_id == order.id,
                    )
                    .limit(self.MAX_ITEMS + 1)
                )
            )
            if (
                unresolved
                or len(operations) > self.MAX_ITEMS
                or any(
                    r.state not in {"succeeded", "cancelled"} or r.created_at > as_of
                    for r in operations
                )
            ):
                return unknown
            kept = False
            facts = []
            for item in items:
                coverage = LocalCoverage().read(db, item, now=as_of)
                returned = retired(db, item.id)
                if (
                    not coverage.complete
                    or not 0 <= returned <= item.quantity
                    or coverage.confirmed_releasable + returned != item.quantity
                ):
                    return unknown
                kept = kept or returned < item.quantity
                facts.append([str(item.id), str(coverage.version), str(returned)])
            completed += int(kept)
            provenance.append(
                [
                    str(order.id),
                    str(allocation.id),
                    facts,
                    [
                        [str(r.id), r.state]
                        for r in sorted(operations, key=lambda r: r.id)
                    ],
                ]
            )
        return PurchaseHistory(
            scope=scope,
            observed_at=as_of,
            complete=True,
            completed_count=completed,
            revision="local-purchases-v2:"
            + digest(
                {
                    "scope": [str(scope.store_id), str(scope.buyer_id)],
                    "orders": provenance,
                }
            ),
        )

    # Never turn a truncated lifetime scan into a complete count. No network I/O
    # or cached approximation while the negotiation transaction owns its locks.
    MAX_ORDERS = 100
    MAX_ITEMS = 500


LOCAL_LEDGER_PURCHASES = LedgerPurchaseHistorySource()
