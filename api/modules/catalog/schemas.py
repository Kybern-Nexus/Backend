"""Strict merchant inputs; identifiers, authority and balances are never mass-assigned."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    BeforeValidator,
    HttpUrl,
    field_validator,
)
from .precision import decimal_quantity, MAX_MONEY

Quantity = Annotated[Decimal, BeforeValidator(decimal_quantity)]
Positive = Annotated[Quantity, Field(gt=0)]
Money = Annotated[int, Field(strict=True, gt=0, le=MAX_MONEY)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("image_url", check_fields=False)
    @classmethod
    def managed_image(cls, value):
        if value is not None:
            raise ValueError("Upload product images through the media endpoint")
        return value

    @field_validator("attributes", check_fields=False)
    @classmethod
    def bounded_attributes(cls, value):
        if value is None:
            return value
        if len(value) > 32 or any(
            not k.strip() or len(k) > 60 or len(v) > 200 for k, v in value.items()
        ):
            raise ValueError("Use at most 32 short named attributes")
        return value


class ProductCreate(Input):
    name: str = Field(min_length=1, max_length=150)
    category: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    attributes: dict[str, str] = Field(default_factory=dict)
    image_url: HttpUrl | None = None
    currency: Literal["NGN"] = "NGN"
    quantity_kind: Literal["count", "measure"] = "count"
    base_unit: str = Field(default="item", min_length=1, max_length=40)
    price_basis_quantity: Positive = Decimal("1")
    asking_price_minor: Money
    private_minimum_minor: Money | None = None
    negotiable: bool = False


class ProductUpdate(Input):
    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=5000)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    image_url: HttpUrl | None = None
    attributes: dict[str, str] | None = None
    asking_price_minor: Money | None = None
    private_minimum_minor: Money | None = None
    negotiable: bool | None = None
    default_variant_id: UUID | None = None
    state: Literal["draft", "published", "archived"] | None = None


class UnitCreate(Input):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=500)
    base_units_per_unit: Positive  # required merchant fact, never guessed
    minimum_quantity: Positive = Decimal("1")
    increment: Positive = Decimal("1")


class VariantCreate(Input):
    sku: str | None = Field(default=None, max_length=80)
    expected_product_version: int | None = Field(default=None, ge=1)
    attributes: dict[str, str] = Field(default_factory=dict)
    asking_price_minor: Money | None = None
    private_minimum_minor: Money | None = None
    units: list[UnitCreate] = Field(min_length=1, max_length=20)


class VariantUpdate(Input):
    expected_version: int = Field(ge=1)
    expected_product_version: int | None = Field(default=None, ge=1)
    sku: str | None = Field(default=None, max_length=80)
    attributes: dict[str, str] | None = None
    asking_price_minor: Money | None = None
    private_minimum_minor: Money | None = None
    active: bool | None = None


class MovementCreate(Input):
    command_id: UUID
    unit_id: UUID
    kind: Literal["restock", "external_sale", "damage", "correction"]
    quantity: Quantity
    reason: str = Field(min_length=1, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)
    expected_product_version: int | None = Field(default=None, ge=1)
    external_total_minor: (
        Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)] | None
    ) = None


class UnitUpdate(Input):
    expected_variant_version: int = Field(ge=1)
    active: bool


class AvailabilityUpdate(Input):
    command_id: UUID
    expected_version: int = Field(ge=1)
    expected_product_version: int | None = Field(default=None, ge=1)
    available_quantity: Annotated[Quantity, Field(ge=0)]


def friendly_validation(errors):
    """Keep safe field locations/types; don't expose rejected inputs or SQL details."""
    messages = {
        "sku": "Please use a product code with no more than 80 characters.",
        "available_quantity": "Please enter how many items you have available, using zero or more.",
        "quantity": "Please enter a valid quantity for this stock update.",
        "asking_price_minor": "Please enter a selling price greater than zero.",
        "private_minimum_minor": "Please enter a minimum price greater than zero.",
        "name": "Please enter a name for this product option.",
        "category": "Please choose a category for your product.",
        "attributes": "Please enter short names and choices for your product options.",
    }
    return [
        {
            "loc": list(e["loc"]),
            "type": e["type"],
            "msg": messages.get(
                str(e["loc"][-1]), "Please check this field and try again."
            ),
        }
        for e in errors
    ]
