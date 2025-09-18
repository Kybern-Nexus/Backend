"""wallet models."""

from sqlalchemy import Column, Float, ForeignKey, Enum, String, DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from uuid import uuid4
from api.v1.database.db import Base
from api.v1.app.models.enums import WalletTransactionType


class Wallet(Base):
    """wallet model class."""

    __tablename__ = "wallets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True, nullable=False
    )
    balance = Column(Float, default=0.0)
    currency = Column(String, default="NGN")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class WalletTransaction(Base):
    """wallet transaction model class."""

    __tablename__ = "wallet_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    wallet_id = Column(UUID(as_uuid=True), ForeignKey("wallets.id"), nullable=False)
    amount = Column(Float, nullable=False)
    type = Column(Enum(WalletTransactionType), nullable=False)
    description = Column(String)
    reference = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
