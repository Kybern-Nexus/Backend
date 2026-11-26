"""Read-only seller refund liabilities, separate from proceeds and wallet cash.

One statement sees cash shortfalls, grants and paid redemptions consistently.
Reservation alone never discharges debt; ownership changes never forgive it.
"""

from sqlalchemy import text


def assess(db, store_id, seller_id):
    row = db.execute(
        text("""
        WITH grants AS (
            SELECT id, refund_id, amount_minor
            FROM commerce_store_credits
            WHERE store_id = :store_id AND seller_id = :seller_id
        ), usage AS (
            SELECT g.id,
                coalesce(sum(a.value::numeric) FILTER (WHERE u.state='consumed'),0) AS consumed,
                coalesce(sum(a.value::numeric) FILTER (WHERE u.state='reserved'),0) AS reserved
            FROM commerce_store_credit_uses u
            CROSS JOIN LATERAL jsonb_each_text(u.allocations) a
            JOIN grants g ON a.key = g.id::text
            WHERE u.store_id = :store_id AND u.state IN ('reserved','consumed')
            GROUP BY g.id
        ), credit AS (
            SELECT coalesce(sum(g.amount_minor-coalesce(u.consumed,0)),0) AS owed,
                coalesce(sum(u.reserved),0) AS reserved,
                coalesce(bool_or(u.consumed<0 OR u.reserved<0
                    OR u.consumed+u.reserved>g.amount_minor),false) AS invalid
            FROM grants g LEFT JOIN usage u ON u.id=g.id
        ), refunds AS (
            SELECT r.expected_minor-r.credited_minor-coalesce(g.amount_minor,0)-coalesce(f.amount_minor,0) AS pending,
                (r.state='review' OR f.reconciliation_required_at IS NOT NULL OR (r.credited_minor>0 AND
                    (w.id IS NULL OR w.journal_id IS NULL OR w.amount_minor<>r.credited_minor))) AS invalid
            FROM buyer_wallet_refunds r
            JOIN commerce_checkout_orders o ON o.id=r.order_id
            JOIN payluk_order_bindings b ON b.attempt_id=r.attempt_id
            JOIN payluk_customer_bindings s ON s.id=b.seller_binding_id
            LEFT JOIN grants g ON g.refund_id=r.id
            LEFT JOIN buyer_refund_funding f ON f.refund_id=r.id AND f.state='credited'
            LEFT JOIN buyer_wallet_credits w ON w.refund_id=r.id
            WHERE o.store_id=:store_id AND s.user_id=:seller_id
        )
        SELECT credit.owed, credit.reserved, credit.invalid,
            coalesce((SELECT sum(greatest(pending,0)) FROM refunds),0) AS cash,
            coalesce((SELECT bool_or(pending<0 OR invalid) FROM refunds),false) AS invalid_cash
        FROM credit
        """),
        {"store_id": store_id, "seller_id": seller_id},
    ).one()
    credit, reserved, cash = int(row.owed), int(row.reserved), int(row.cash)
    invalid = bool(row.invalid or row.invalid_cash or credit < 0)
    return {
        "cash_refund_owed_minor": str(cash),
        "store_credit_owed_minor": str(max(0, credit)),
        "store_credit_reserved_minor": str(max(0, reserved)),
        "refund_obligations_require_review": invalid,
        "refund_obligations_block_payout": invalid or cash > 0,
    }


def blocks_payout(db, store_id):
    """Original sellers' obligations cannot disappear on a store-owner change."""
    from sqlalchemy import select, union

    from api.infrastructure.payluk_models import PaylukCustomerBinding
    from api.infrastructure.payluk_order_models import PaylukOrderBinding
    from api.modules.buyer_wallet.models import WalletRefund

    from .order_models import CheckoutOrder
    from .store_credit_models import StoreCredit

    sellers = db.scalars(
        union(
            select(StoreCredit.seller_id).where(StoreCredit.store_id == store_id),
            select(PaylukCustomerBinding.user_id)
            .join(
                PaylukOrderBinding,
                PaylukOrderBinding.seller_binding_id == PaylukCustomerBinding.id,
            )
            .join(
                WalletRefund, WalletRefund.attempt_id == PaylukOrderBinding.attempt_id
            )
            .join(CheckoutOrder, CheckoutOrder.id == WalletRefund.order_id)
            .where(CheckoutOrder.store_id == store_id),
        )
    )
    return any(
        assess(db, store_id, seller)["refund_obligations_block_payout"]
        for seller in sellers
    )
