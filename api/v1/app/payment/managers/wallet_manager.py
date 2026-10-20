"""Local seller wallets and their ledger entries."""
from math import isfinite

from fastapi import HTTPException

from api.v1.app.payment.models.wallet_model import Wallet, WalletTransaction
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import WalletTransactionType
from api.v1.database.transactions import transactional, identifier
from api.v1.utils.decorators import service_handler


class WalletManager:
    @staticmethod
    @service_handler("Credit wallet")
    @transactional
    async def credit_wallet(user_id, amount, reference, description="Order payout", *, db=None):
        amount = float(amount)
        if not isfinite(amount) or amount <= 0:
            raise HTTPException(status_code=400, detail="Wallet credit must be positive.")
        # Lock the owner even if no wallet exists yet; concurrent first credits serialize.
        user = db.query(User).filter(User.id == identifier(user_id)).with_for_update().first()
        if user is None:
            raise HTTPException(status_code=404, detail="Seller not found.")
        wallet = db.query(Wallet).filter(Wallet.user_id == user.id).with_for_update().first()
        if wallet is None:
            wallet = Wallet(user_id=user.id, balance=0.0, currency="NGN")
            db.add(wallet)
            db.flush()
        existing = db.query(WalletTransaction).filter(
            WalletTransaction.wallet_id == wallet.id,
            WalletTransaction.reference == reference,
            WalletTransaction.type == WalletTransactionType.credit,
        ).first()
        if existing:
            return {"message": "Wallet already credited."}
        wallet.balance += amount
        db.add(WalletTransaction(
            wallet_id=wallet.id, amount=amount, type=WalletTransactionType.credit,
            description=description, reference=reference,
        ))
        db.flush()
        return {"message": "Wallet credited successfully."}
