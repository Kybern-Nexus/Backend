#!/usr/bin/python3


from enum import Enum


class OrderStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    cancel = "canceled"


class RoleType(str, Enum):
    merchant = "merchant"
    buyer = "buyer"
    admin = "admin"


class DeliveryStatus(str, Enum):
    pending = "pending"
    shipped = "shipped"
    delivered = "delivered"


class ProductStatus(str, Enum):
    available = "available"
    unavailable = "unavailable"
    limited = "limited"


class StoreStatus(Enum):
    ACTIVE = 'active'
    INACTIVE = 'inactive'
    SUSPENDED = 'suspended'

