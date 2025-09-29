"""negotiation model."""

from sqlalchemy import Column, Enum, ForeignKey, Integer, DateTime, Boolean
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime
import uuid
from api.v1.database.db import Base
from api.v1.app.enums.enums import NegotiationStatus
from api.v1.app.store.models.product_model import Product


class Negotiation(Base):
    """negotiation model."""

    __tablename__ = "negotiations"

    negotiation_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.product_id"))
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    status = Column(Enum(NegotiationStatus), default=NegotiationStatus.ACTIVE)
    current_offer = Column(Integer, nullable=True)
    finalized_price = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        default=datetime.now,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        default=datetime.now,
    )
    negotiation_round = Column(Integer, default=1, nullable=False)
    # relationships
    product = relationship(Product, back_populates="negotiations")
    bids = relationship("NegotiationBid", back_populates="negotiation")


class NegotiationBid(Base):
    """negotiation bid model."""

    __tablename__ = "negotiation_bids"

    bid_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    negotiation_id = Column(
        UUID(as_uuid=True), ForeignKey("negotiations.negotiation_id")
    )
    sender_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    offer_price = Column(Integer, nullable=False)
    is_auto_generated = Column(Boolean, default=False)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        default=datetime.now,
    )

    negotiation = relationship("Negotiation", back_populates="bids")
