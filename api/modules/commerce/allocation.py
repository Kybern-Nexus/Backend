"""Exact calculation primitives; no provider calls, settlement or refund authority."""

from typing import Literal, Mapping
from api.modules.catalog.precision import MAX_MONEY

DELIVERY_POLICY = "merchandise-proportional-largest-remainder-v1"
STANDARD_COMMISSION_BPS = 500
COMMISSION_POLICY = "launch-item-5pct-half-up-v2"


def money(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_MONEY:
        raise ValueError("Money must be bounded nonnegative integer kobo")
    return value


def allocate_delivery(fee_minor: int, items: Mapping[str, int]) -> dict[str, int]:
    """Conserve every kobo; largest fractional remainder, lexical key tie-break.

    Keys are immutable internal line keys, never positions or public labels.
    Zero-value lines receive zero; positive fees cannot use a zero-value basket.
    """
    money(fee_minor)
    if not items or any(not isinstance(k, str) or not k for k in items):
        raise ValueError("Nonempty immutable line keys are required")
    weights = {k: money(v) for k, v in items.items()}
    total = sum(weights.values())
    if total > MAX_MONEY:
        raise ValueError("Merchandise subtotal exceeds supported amount")
    if total == 0:
        if fee_minor:
            raise ValueError("A positive delivery fee needs positive merchandise")
        return {k: 0 for k in sorted(weights)}
    shares = {k: (fee_minor * weights[k]) // total for k in sorted(weights)}
    remaining = fee_minor - sum(shares.values())
    ranked = sorted(weights, key=lambda k: (-(fee_minor * weights[k] % total), k))
    for key in ranked[:remaining]:
        shares[key] += 1
    return shares


def item_commission(merchandise_minor: int, *, waiver_eligible: bool, basis_points: int = STANDARD_COMMISSION_BPS) -> int:
    """Caller supplies verified waiver eligibility; never infer activation dates.

    Per-item rounding uses rational half-up kobo, matching catalog line rounding.
    This calculates the launch platform component only, never provider fees/tax.
    """
    money(merchandise_minor)
    if type(waiver_eligible) is not bool:
        raise ValueError("Verified explicit waiver eligibility is required")
    if type(basis_points) is not int or basis_points not in {0, 300, 500}:
        raise ValueError("Unsupported locked commission rate")
    return 0 if waiver_eligible else (merchandise_minor * basis_points + 5000) // 10000


def original_delivery_refund(
    allocated_delivery_minor: int,
    *,
    reason: Literal["seller_fault", "change_of_mind"],
) -> int:
    """Full-line refund component only; not an instruction to move money.

    Caller must supply an authorized reason and a frozen line allocation.
    Partial quantities, return shipping and provider/commission reversals remain
    separate policies and cannot be inferred by this helper.
    """
    money(allocated_delivery_minor)
    if reason not in {"seller_fault", "change_of_mind"}:
        raise ValueError("An authorized refund reason is required")
    return allocated_delivery_minor if reason == "seller_fault" else 0


def allocate_discount(
    discount_minor: int, items: Mapping[str, int], *, eligible_keys: frozenset[str]
) -> dict[str, int]:
    """Merchant-funded promotion only; commission bases remain unchanged."""
    shares = allocate_delivery(0, items)  # Validate the complete frozen basis.
    money(discount_minor)
    if not isinstance(eligible_keys, frozenset) or not eligible_keys <= items.keys():
        raise ValueError("Explicit eligible immutable line keys are required")
    eligible = {k: items[k] for k in eligible_keys}
    if discount_minor > sum(eligible.values()):
        raise ValueError("Discount exceeds eligible merchandise")
    if eligible:
        shares.update(allocate_delivery(discount_minor, eligible))
    elif discount_minor:
        raise ValueError("A discount needs eligible merchandise")
    return shares


def promotion_breakdown(
    agreed_minor: Mapping[str, int],
    *,
    discount_minor: int,
    eligible_keys: frozenset[str],
    provider_fees_minor: Mapping[str, int],
    waiver_eligible: bool,
) -> dict[str, dict[str, int]]:
    """Internal quote calculation, not a payable order or provider-fee estimate.

    Agreed amounts are authoritative negotiated/listed prices BEFORE promotion.
    Provider fees must already be confirmed per line by the owning integration;
    do not guess or proportionally assign an unknown provider cost here.
    No tax, return shipping, carrier advance or subsidy is silently added.
    """
    if provider_fees_minor.keys() != agreed_minor.keys():
        raise ValueError("Confirmed provider fees are required for every line")
    discounts = allocate_discount(
        discount_minor, agreed_minor, eligible_keys=eligible_keys
    )
    if sum(money(v) for v in provider_fees_minor.values()) > MAX_MONEY:
        raise ValueError("Provider fees exceed supported amount")
    lines = {}
    for key in sorted(agreed_minor):
        paid = agreed_minor[key] - discounts[key]
        commission = item_commission(agreed_minor[key], waiver_eligible=waiver_eligible)
        provider_fee = money(provider_fees_minor[key])
        net = paid - commission - provider_fee
        if net < 0:
            raise ValueError(
                "Promotion cannot cover commission and confirmed provider fees"
            )
        lines[key] = {
            "commission_basis_minor": agreed_minor[key],
            "discount_minor": discounts[key],
            "paid_merchandise_minor": paid,
            "commission_minor": commission,
            "provider_fee_minor": provider_fee,
            "seller_net_minor": net,
        }
    return lines


def cumulative_refund(
    *,
    paid_merchandise_minor: int,
    original_commission_minor: int,
    allocated_delivery_minor: int,
    purchased_quantity: str,
    refunded_quantity: str,
    seller_fault_quantity: str,
) -> dict[str, int]:
    """Cumulative entitlements from frozen facts, never per-command rounding.

    The workflow must lock and persist cumulative quantities, subtract previously
    committed entitlements and deduplicate commands. Separate fault quantity
    prevents change-of-mind returns acquiring delivery refunds when reasons mix.
    No provider-fee refund or return-shipping amount is inferred.
    """
    from fractions import Fraction
    from api.modules.catalog.precision import decimal_quantity

    purchased = decimal_quantity(purchased_quantity)
    refunded = decimal_quantity(refunded_quantity)
    fault = decimal_quantity(seller_fault_quantity)
    if not 0 <= fault <= refunded <= purchased or purchased <= 0:
        raise ValueError("Cumulative refund quantities must fit the original purchase")

    def share(amount, quantity):
        money(amount)
        ratio = Fraction(amount) * Fraction(quantity) / Fraction(purchased)
        return (2 * ratio.numerator + ratio.denominator) // (2 * ratio.denominator)

    return {
        "merchandise_refund_minor": share(paid_merchandise_minor, refunded),
        "commission_reversal_minor": share(original_commission_minor, refunded),
        "original_delivery_refund_minor": share(allocated_delivery_minor, fault),
    }


def cumulative_eligible_proceeds(
    *,
    seller_net_minor,
    purchased_quantity,
    blocked_quantity,
    blocked_minor,
    released_quantity,
):
    """Allocate the exact unheld remainder; complementary rounding must conserve kobo."""
    from fractions import Fraction
    from api.modules.catalog.precision import decimal_quantity

    money(seller_net_minor)
    money(blocked_minor)
    purchased = decimal_quantity(purchased_quantity)
    blocked = decimal_quantity(blocked_quantity)
    released = decimal_quantity(released_quantity)
    if (
        not 0 <= blocked <= purchased
        or not 0 <= released <= purchased - blocked
        or not 0 <= blocked_minor <= seller_net_minor
    ):
        raise ValueError("Eligible proceeds must fit the original paid allocation")
    eligible = purchased - blocked
    if not eligible:
        return 0
    value = (
        Fraction(seller_net_minor - blocked_minor)
        * Fraction(released)
        / Fraction(eligible)
    )
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)
