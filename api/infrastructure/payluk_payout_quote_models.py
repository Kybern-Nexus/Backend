"""Durable, unexecuted provider intents and explicit merchant fee consent."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukPayoutQuote(Base):
    __tablename__ = "payluk_payout_quotes"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    bank_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_seller_banks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    reference = Column(String(80), nullable=False, unique=True)
    credential_scope = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)  # Bank amount, not total debit.
    fee_minor = Column(BigInteger)
    provider_id = Column(String(24))
    version = Column(String(64))
    encrypted_record = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    payout_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payout_requests.id", ondelete="RESTRICT"),
        unique=True,
    )
    __table_args__ = (
        UniqueConstraint(
            "store_id", "client_id", name="uq_payluk_payout_quote_command"
        ),
        CheckConstraint(
            "amount_minor>=100000 AND amount_minor<=9007199254740991 AND (fee_minor IS NULL OR (fee_minor>=0 AND amount_minor::numeric+fee_minor<=9007199254740991)) AND state IN ('unknown','quoted','review','consumed') AND expires_at>created_at",
            name="ck_payluk_payout_quote",
        ),
    )
