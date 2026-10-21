from sqlalchemy import Column, String, BigInteger, Integer, DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class SearchState(Base):
    __tablename__ = "catalog_search_state"
    # Retained without parent FK: hard deletion must leave a durable tombstone.
    product_id = Column(UUID(as_uuid=True), primary_key=True)
    store_id = Column(UUID(as_uuid=True), nullable=False)
    revision = Column(BigInteger, nullable=False, server_default="1")
    requested_revision = Column(BigInteger, nullable=False, server_default="0")
    indexed_revision = Column(BigInteger, nullable=False, server_default="0")
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    next_attempt_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    attempts = Column(Integer, nullable=False, server_default="0")
    last_error = Column(String(64))
    changed_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SearchGeneration(Base):
    __tablename__ = "catalog_search_generations"
    name = Column(String(160), primary_key=True)
    state = Column(String(16), nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
