"""Exact provider major-unit prices converted to integer kobo without rounding."""

from decimal import Decimal, InvalidOperation


def minor_from_major(value):
    if type(value) not in {int, str, Decimal}:
        raise ValueError("Exact shipping price required")
    try:
        amount = Decimal(value)
        if (
            not amount.is_finite()
            or amount < 0
            or amount.as_tuple().exponent < -2
            or amount > Decimal("90071992547409.91")
        ):
            raise ValueError()
        return int(amount * 100)
    except (ValueError, InvalidOperation):
        raise ValueError("Invalid shipping price") from None
