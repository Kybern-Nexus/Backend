"""Payment records and atomic seller settlement in PostgreSQL."""
from decimal import Decimal

from fastapi import HTTPException

from api.v1.utils.paystack import PaystackService
from api.v1.utils.decorators import service_handler
from api.v1.app.cart.managers.order_manager import owned_order
from api.v1.app.payment.models.transaction_model import Transaction
from api.v1.app.payment.managers.wallet_manager import WalletManager
from api.v1.app.enums.enums import PaymentStatus, OrderStatus, DeliveryStatus, TransactionStatus
from api.v1.database.transactions import transactional


class PaymentManager:
    @staticmethod
    @service_handler("Verify payment")
    async def verify(reference):
        response = await PaystackService.verify_payment(reference)
        data = response.get("data") or {}
        if not response.get("status") or data.get("status") != "success":
            raise HTTPException(status_code=400, detail="Payment verification failed.")
        return await PaymentManager._record_verified(reference, data)

    @staticmethod
    @transactional
    async def _record_verified(reference, data, *, db=None):
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict) or not metadata.get("order_id") or not metadata.get("user_id"):
            raise HTTPException(status_code=400, detail="Payment metadata is missing.")
        order = owned_order(db, metadata["order_id"], metadata["user_id"], lock=True)
        expected_kobo = int(Decimal(order.total_amount) * 100)
        if data.get("reference") != reference or data.get("currency") != "NGN" or data.get("amount") != expected_kobo:
            raise HTTPException(status_code=400, detail="Payment reference, currency, or amount does not match the order.")
        transaction = db.query(Transaction).filter(Transaction.reference == reference).with_for_update().first()
        if transaction and (transaction.order_id != order.order_id or transaction.user_id != order.user_id):
            raise HTTPException(status_code=409, detail="Payment reference belongs to another order.")
        other = db.query(Transaction).filter(
            Transaction.order_id == order.order_id, Transaction.reference != reference,
            Transaction.status.in_([TransactionStatus.confirmed, TransactionStatus.released]),
        ).first()
        if other:
            raise HTTPException(status_code=409, detail="Order already has a verified payment.")
        if transaction and transaction.status == TransactionStatus.released:
            return {"message": "Payment already released", "order_id": str(order.order_id)}
        if transaction is None:
            transaction = Transaction(
                reference=reference, order_id=order.order_id, user_id=order.user_id,
                amount=float(order.total_amount), commission=0.0,
            )
            db.add(transaction)
        transaction.status = TransactionStatus.confirmed
        order.payment_status = PaymentStatus.successful
        db.flush()
        return {"message": "Payment verified successfully", "order_id": str(order.order_id)}

    @staticmethod
    @service_handler("Release payment")
    @transactional
    async def release_payment(order_id, buyer_id, *, db=None):
        order = owned_order(db, order_id, buyer_id, lock=True)
        if order.is_cancelled or order.order_status == OrderStatus.cancelled:
            raise HTTPException(status_code=400, detail="Cannot settle a cancelled order.")
        transaction = db.query(Transaction).filter(
            Transaction.order_id == order.order_id,
            Transaction.status.in_([TransactionStatus.confirmed, TransactionStatus.released]),
        ).with_for_update().one_or_none()
        if transaction is None or order.payment_status != PaymentStatus.successful:
            raise HTTPException(status_code=400, detail="Order has no verified payment.")
        if transaction.status == TransactionStatus.released:
            raise HTTPException(status_code=400, detail="Funds already released.")
        if order.seller_id is None:
            raise HTTPException(status_code=400, detail="Seller not found on order.")
        payout = Decimal(str(transaction.amount)) - Decimal(str(transaction.commission))
        await WalletManager.credit_wallet(
            user_id=order.seller_id, amount=payout, reference=transaction.reference,
            description=f"Payout for order {order.order_id}", db=db,
        )
        order.order_status = OrderStatus.delivered
        order.delivery_status = DeliveryStatus.delivered
        transaction.status = TransactionStatus.released
        db.flush()
        return {"message": "Payment released to seller successfully."}
