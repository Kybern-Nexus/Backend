"""Relational pricing, explicit measure conversions and guarded stock positions."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    Index,
    String,
    Text,
    Boolean,
    BigInteger,
    Integer,
    ForeignKey,
    Numeric,
    DateTime,
    CheckConstraint,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class CatalogProduct(Base):
    __tablename__ = "catalog_products"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True
    )
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=False, default="")
    category = Column(String(100), nullable=False)
    attributes = Column(JSONB, nullable=False, default=dict)
    image_url = Column(Text)
    currency = Column(String(3), nullable=False, default="NGN")
    quantity_kind = Column(String(12), nullable=False)
    base_unit = Column(String(40), nullable=False)
    price_basis_quantity = Column(Numeric(24, 6), nullable=False)
    asking_price_minor = Column(BigInteger, nullable=False)
    private_minimum_minor = Column(BigInteger)
    negotiable = Column(Boolean, nullable=False, default=False)
    default_variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_variants.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_catalog_products_default_variant",
        ),
        nullable=True,
    )
    state = Column(String(16), nullable=False, default="draft", index=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    __table_args__ = (
        Index(
            "ix_catalog_product_comparison", "name", "category", "currency", "base_unit"
        ),
        CheckConstraint("currency = 'NGN'", name="ck_catalog_currency"),
        CheckConstraint(
            "quantity_kind IN ('count','measure')", name="ck_catalog_quantity_kind"
        ),
        CheckConstraint(
            "state IN ('draft','published','archived')", name="ck_catalog_state"
        ),
        CheckConstraint(
            "price_basis_quantity > 0 AND asking_price_minor > 0",
            name="ck_catalog_positive_price",
        ),
        CheckConstraint(
            "private_minimum_minor IS NULL OR private_minimum_minor > 0",
            name="ck_catalog_positive_minimum",
        ),
    )


class CatalogVariant(Base):
    __tablename__ = "catalog_variants"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sku = Column(String(80), nullable=False)
    attributes = Column(JSONB, nullable=False, default=dict)
    asking_price_minor = Column(BigInteger)
    private_minimum_minor = Column(BigInteger)
    active = Column(Boolean, nullable=False, default=True)
    on_hand_base = Column(Numeric(24, 6), nullable=False, default=0)
    reserved_base = Column(Numeric(24, 6), nullable=False, default=0)
    version = Column(Integer, nullable=False, default=1)
    __table_args__ = (
        UniqueConstraint("product_id", "sku", name="uq_catalog_variant_sku"),
        CheckConstraint(
            "on_hand_base >= reserved_base AND reserved_base >= 0",
            name="ck_catalog_stock_nonnegative",
        ),
        CheckConstraint(
            "asking_price_minor IS NULL OR asking_price_minor > 0",
            name="ck_variant_positive_price",
        ),
        CheckConstraint(
            "private_minimum_minor IS NULL OR private_minimum_minor > 0",
            name="ck_variant_positive_minimum",
        ),
    )


class CatalogUnit(Base):
    __tablename__ = "catalog_units"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_variants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(40), nullable=False)
    description = Column(String(500), nullable=False, default="")
    base_units_per_unit = Column(Numeric(24, 6), nullable=False)
    minimum_quantity = Column(Numeric(24, 6), nullable=False)
    increment = Column(Numeric(24, 6), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    __table_args__ = (
        UniqueConstraint("variant_id", "name", name="uq_catalog_variant_unit"),
        CheckConstraint(
            "base_units_per_unit > 0 AND minimum_quantity > 0 AND increment > 0",
            name="ck_catalog_unit_positive",
        ),
    )


class StockMovement(Base):
    __tablename__ = "catalog_stock_movements"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_variants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    unit_id = Column(UUID(as_uuid=True), ForeignKey("catalog_units.id"), nullable=False)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    command_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    kind = Column(String(24), nullable=False)
    quantity = Column(Numeric(24, 6), nullable=False)
    delta_base = Column(Numeric(24, 6), nullable=False)
    balance_after = Column(Numeric(24, 6), nullable=False)
    reason = Column(String(500), nullable=False)
    external_total_minor = Column(BigInteger)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("variant_id", "command_id", name="uq_catalog_stock_command"),
        CheckConstraint(
            "kind IN ('restock','external_sale','damage','correction')",
            name="ck_catalog_movement_kind",
        ),
        CheckConstraint(
            "delta_base <> 0 AND balance_after >= 0", name="ck_catalog_movement_delta"
        ),
        CheckConstraint(
            "external_total_minor IS NULL OR (kind = 'external_sale' AND external_total_minor >= 0)",
            name="ck_catalog_external_amount",
        ),
    )
