"""transaction module."""

import uuid
from sqlalchemy import Column, String, Float, Enum, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from api.v1.database.db import Base
from api.v1.app.enums.enums import TransactionStatus


class Transaction(Base):
    """transaction model."""

    __tablename__ = "transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    order_id = Column(UUID(as_uuid=True), nullable=False)
    reference = Column(String, unique=True, nullable=False)
    amount = Column(Float, nullable=False)
    commission = Column(Float, nullable=False)
    status = Column(Enum(TransactionStatus), default=TransactionStatus.pending)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
