"""Store-scoped local funding evidence, deliberately not purchase completion.

T-02 handover/fulfilment and T-04 dispute/resolution coverage must be available
before this source can establish first-time/regular-customer eligibility.
Neither paid state nor an accounting reclassification proves delivery.
"""

from sqlalchemy import select
from api.modules.commerce.ledger_models import LedgerJournal
from api.modules.commerce.payment_models import PaymentAttempt, PaymentRecovery
from api.modules.commerce.order_models import CheckoutOrder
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
        # Confirm local financial evidence access in the same transaction, but
        # do not turn missing fulfilment/resolution coverage into zero purchases.
        self.funded_candidates(db, scope, limit=1)
        return PurchaseHistory(scope=scope, observed_at=as_of)


LOCAL_LEDGER_PURCHASES = LedgerPurchaseHistorySource()
