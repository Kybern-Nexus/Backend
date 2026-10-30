"""Immutable verified-purchase feedback and participant-only follow-ups."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    Text,
    Integer,
    ForeignKey,
    DateTime,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class Review(Base):
    __tablename__ = "purchase_reviews"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    product_id = Column(UUID(as_uuid=True), ForeignKey("catalog_products.id"))
    target_kind = Column(String(8), nullable=False)
    target_id = Column(UUID(as_uuid=True), nullable=False)
    rating = Column(Integer, nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint(
            "order_id", "target_kind", "target_id", name="uq_review_purchase_target"
        ),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_review_rating"),
        CheckConstraint(
            "(target_kind='store' AND product_id IS NULL AND target_id=store_id) OR (target_kind='product' AND product_id IS NOT NULL AND target_id=product_id)",
            name="ck_review_target",
        ),
        Index("ix_review_target", "target_kind", "target_id", "created_at"),
    )


class ReviewComment(Base):
    __tablename__ = "purchase_review_comments"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_reviews.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    role = Column(String(12), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("actor_id", "client_id", name="uq_review_comment_command"),
        CheckConstraint("role IN ('buyer','merchant')", name="ck_review_comment_role"),
    )


class ReviewReport(Base):
    __tablename__ = "purchase_review_reports"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    reason = Column(String(24), nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("review_id", "actor_id", name="uq_review_report_actor"),
        CheckConstraint(
            "reason IN ('personal_information','abuse','spam','other')",
            name="ck_review_report_reason",
        ),
    )


class ReviewModeration(Base):
    __tablename__ = "purchase_review_moderation"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    comment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_review_comments.id", ondelete="CASCADE"),
    )
    command_id = Column(UUID(as_uuid=True), nullable=False, unique=True)
    staff_subject = Column(String(128), nullable=False)
    evidence_ref = Column(String(160), nullable=False)
    sequence = Column(Integer, nullable=False)
    action = Column(String(8), nullable=False)
    reason = Column(String(24), nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("review_id", "sequence", name="uq_review_moderation_sequence"),
        CheckConstraint(
            "action IN ('hide','restore') AND reason IN ('personal_information','spam','threats','abuse') AND sequence>0",
            name="ck_review_moderation_action",
        ),
    )


class ReviewPhoto(Base):
    __tablename__ = "purchase_review_photos"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    comment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_review_comments.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    source_sha256 = Column(String(64), nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
