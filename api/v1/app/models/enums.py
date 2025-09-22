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
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"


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


class CounterStrategy(str, Enum):
    conservative = (
        "conservative"  # Offers slight price decrease, LAP = 8000, counter = 9500
    )
    aggressive = "aggressive"  # Offer reduced more significantly, Closer to LAP quickly	LAP = 8000, counter = 8500
    fixed_step = "fixed_step"  # Always subtracts a fixed amount from the current price	-500 on each counter.


class NegotiationStatus(str, Enum):
    ACTIVE = "active"
    CONCLUDED = "concluded"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    DISPUTED = "disputed"


class TransactionStatus(str, Enum):
    pending = "pending"
    confirmed = "confirmed"
    released = "released"
    failed = "failed"


class WalletTransactionType(str, Enum):
    credit = "credit"
    debit = "debit"
    withdrawal = "withdrawal"
