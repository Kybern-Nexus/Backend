#!/usr/bin/python3


from enum import Enum


class OrderStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"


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


class PaymentStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    successful = "successful"
    failed = "failed"


class CancellationReasonEnum(str, Enum):
    CHANGED_MIND = "Changed my mind"
    FOUND_BETTER_PRICE = "Found a better price elsewhere"
    ORDERED_BY_MISTAKE = "Ordered by mistake"
    DELIVERY_TIME_TOO_LONG = "Delivery time is too long"
    ITEM_NOT_NEEDED_ANYMORE = "Item not needed anymore"
    OTHER = "Other"


