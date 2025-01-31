#!/usr/bin/python3


import uuid
from datetime import datetime

import sqlalchemy
from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Enum, Index, Integer, Float
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from .enums import OrderStatus, DeliveryStatus
from ...database.db import Base


class Order(Base):
    __tablename__ = "orders"
    order_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # quantity = Column(Integer, nullable=False, default=1, comment="This holds the quantity of the items ordered.")
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False,
                     comment="Links to the User who owns the order.")
    total_amount = Column(Float, nullable=False, comment="This indicate the total amount of all the goods bought.")
    store_id = Column(UUID)
    # Order status using Enum
    order_status = Column(
        Enum(OrderStatus),
        default=OrderStatus.pending.name,
        nullable=False)

    delivery_status = Column(Enum(DeliveryStatus), default=DeliveryStatus.pending.name, nullable=False)
