"""Exact catalog arithmetic. No binary floats, inferred measures or silent truncation."""

from decimal import Decimal, localcontext
from fractions import Fraction
import re

MAX_QUANTITY = Decimal("1000000000000")
MAX_MONEY = 9007199254740991  # exact interoperable JSON integer bound


def decimal_quantity(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("Use an exact decimal string for quantity")
    text = str(value)
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?", text):
        raise ValueError(
            "Quantity supports at most six decimal places, without exponents"
        )
    result = Decimal(text)
    if abs(result) > MAX_QUANTITY:
        raise ValueError("Quantity exceeds the supported range")
    return result


def text(value):
    return (
        format(value, "f").rstrip("0").rstrip(".")
        if "." in format(value, "f")
        else format(value, "f")
    )


def converted(quantity, factor):
    with localcontext() as ctx:
        ctx.prec = 60
        result = quantity * factor
        if abs(result) > MAX_QUANTITY or result != result.quantize(Decimal(".000001")):
            raise ValueError("Conversion must fit six exact base-unit decimal places")
        return result


def aligned(value, step):
    return (Fraction(value) / Fraction(step)).denominator == 1


def line_amount(price, base_quantity, price_basis, *, minimum=False):
    amount = Fraction(price) * Fraction(base_quantity) / Fraction(price_basis)
    n, d = amount.numerator, amount.denominator
    result = (n + d - 1) // d if minimum else (2 * n + d) // (2 * d)
    if not 0 < result <= MAX_MONEY:
        raise ValueError("Line amount is outside the supported money range")
    return result
