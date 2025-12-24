#!/usr/bin/python3


from enum import Enum


class OrderStatus(str, Enum):
    """order status enum."""

    pending = "pending"
    processing = "processing"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"


class RoleType(str, Enum):
    """role type enum."""

    MERCHANT = "MERCHANT"
    BUYER = "BUYER"
    UNSET = "UNSET"


class AuthProvider(str, Enum):
    """auth provider enum."""

    EMAIL_PASSWORD = "email_password"
    GOOGLE = "google"


class DeliveryStatus(str, Enum):
    pending = "pending"
    shipped = "shipped"
    delivered = "delivered"


class ProductStatus(str, Enum):
    """product status enum."""

    available = "available"
    unavailable = "unavailable"
    limited = "limited"


class StoreStatus(str, Enum):
    """store status enum."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    SUSPENDED = "SUSPENDED"


class PaymentStatus(str, Enum):
    """payment status enum."""

    pending = "pending"
    processing = "processing"
    successful = "successful"
    failed = "failed"


class CancellationReasonEnum(str, Enum):
    """cancellation reason enum."""

    CHANGED_MIND = "Changed my mind"
    FOUND_BETTER_PRICE = "Found a better price elsewhere"
    ORDERED_BY_MISTAKE = "Ordered by mistake"
    DELIVERY_TIME_TOO_LONG = "Delivery time is too long"
    ITEM_NOT_NEEDED_ANYMORE = "Item not needed anymore"
    OTHER = "Other"


class CounterStrategy(str, Enum):
    """counter strategy enum."""

    conservative = (
        "conservative"  # Offers slight price decrease, LAP = 8000, counter = 9500
    )
    aggressive = "aggressive"  # Offer reduced more significantly, Closer to LAP quickly	LAP = 8000, counter = 8500
    fixed_step = "fixed_step"  # Always subtracts a fixed amount from the current price	-500 on each counter.


class NegotiationStatus(str, Enum):
    """negotiation status enum."""

    ACTIVE = "ACTIVE"
    CONCLUDED = "CONCLUDED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    DISPUTED = "DISPUTED"


class TransactionStatus(str, Enum):
    """transaction status enum."""

    pending = "pending"
    confirmed = "confirmed"
    released = "released"
    failed = "failed"


class WalletTransactionType(str, Enum):
    """wallet transaction type enum."""

    credit = "credit"
    debit = "debit"
    withdrawal = "withdrawal"
