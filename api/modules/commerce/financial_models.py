"""Private immutable review terms; never a funded order or commission lock."""

from sqlalchemy import Column, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class CheckoutFinancialTerms(Base):
    __tablename__ = "commerce_checkout_financial_terms"
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_reviews.id", ondelete="CASCADE"),
        primary_key=True,
    )
    policy = Column(String(60), nullable=False)
    review_digest = Column(String(64), nullable=False)
    terms = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
