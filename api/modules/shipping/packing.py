"""Merchant-confirmed packaging. Content quantity is independent of box capacity."""

from decimal import ROUND_CEILING, Decimal
from fractions import Fraction
import re
from typing import Annotated, Literal
from uuid import NAMESPACE_DNS, UUID, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.modules.catalog.models import CatalogProduct, CatalogUnit, CatalogVariant
from api.modules.commerce.fulfilment import merchant_store

from .models import ShippingStoreSettings
from .schemas import CheckoutAddress, Dimensions

Amount = Annotated[Decimal, Field(gt=0, le=1000000, max_digits=15, decimal_places=6)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Pack(Input):
    capacity: Amount
    tare_weight_kg: Decimal = Field(ge=0, le=100, decimal_places=3)
    dimensions_cm: Dimensions


class Profile(Input):
    id: UUID
    name: str = Field(min_length=2, max_length=80)
    category_id: int = Field(strict=True, ge=1, le=2147483647)
    quantity_kind: Literal["count", "measure"]
    base_unit: str = Field(min_length=1, max_length=40)
    content_weight_kg_per_base: Amount
    packs: list[Pack] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def distinct_capacities(self):
        capacities = [p.capacity for p in self.packs]
        if len(set(capacities)) != len(capacities):
            raise ValueError("Use one packing rule per capacity")
        if self.quantity_kind == "count" and any(
            c != c.to_integral_value() for c in capacities
        ):
            raise ValueError("Counted products need whole-item pack capacities")
        mass_kg = {
            "kg": Decimal(1),
            "g": Decimal("0.001"),
            "mg": Decimal("0.000001"),
            "tonne": Decimal(1000),
        }
        if (
            self.quantity_kind == "measure"
            and self.base_unit.casefold() in mass_kg
            and self.content_weight_kg_per_base != mass_kg[self.base_unit.casefold()]
        ):
            raise ValueError(
                "Content weight must match the product’s mass base unit; record packaging separately"
            )
        if any(
            p.capacity * self.content_weight_kg_per_base + p.tare_weight_kg > 1000
            for p in self.packs
        ):
            raise ValueError("A packed parcel must weigh at most 1000 kg")
        return self


class Assignment(Input):
    variant_id: UUID
    profile_id: UUID


class Settings(Input):
    origin: CheckoutAddress | None = None
    profiles: list[Profile] = Field(default_factory=list, max_length=100)
    assignments: list[Assignment] = Field(default_factory=list, max_length=1000)
    default_profile_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        ids = [p.id for p in self.profiles]
        variants = [a.variant_id for a in self.assignments]
        if len(set(ids)) != len(ids) or len(set(variants)) != len(variants):
            raise ValueError("Profiles and variant assignments must be unique")
        if any(a.profile_id not in ids for a in self.assignments):
            raise ValueError("Choose a saved shipping profile")
        defaults = {p.id: p for p in self.profiles}
        if len(set(self.default_profile_ids)) != len(self.default_profile_ids) or any(
            ident not in defaults for ident in self.default_profile_ids
        ):
            raise ValueError("Choose each saved default profile once")
        bases = [
            (defaults[ident].quantity_kind, defaults[ident].base_unit)
            for ident in self.default_profile_ids
        ]
        if len(set(bases)) != len(bases):
            raise ValueError(
                "Choose one default profile per quantity type and base unit"
            )
        return self


class Update(Settings):
    expected_revision: int = Field(strict=True, ge=0)


def reject(message):
    raise HTTPException(409, message)


_NG_PHONE_RE = re.compile(r"^(?:\+234|0)[789][01][0-9]{8}$")
_KNOWN_STATES = (
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue",
    "Borno", "Cross River", "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu", "FCT",
    "Gombe", "Imo", "Jigawa", "Kaduna", "Kano", "Katsina", "Kebbi", "Kogi",
    "Kwara", "Lagos", "Nasarawa", "Niger", "Ogun", "Ondo", "Osun", "Oyo",
    "Plateau", "Rivers", "Sokoto", "Taraba", "Yobe", "Zamfara",
)


def _default_origin(db, store) -> dict | None:
    if store is None:
        return None
    from api.v1.app.user.models.user_model import User

    addr = store.address if isinstance(store.address, dict) else {}
    merchant = db.get(User, store.owner_id) if store.owner_id else None
    raw_phone = (
        (addr.get("phone") if isinstance(addr.get("phone"), str) else None)
        or (getattr(merchant, "phone", None) or "")
    ).strip()
    if not _NG_PHONE_RE.match(raw_phone):
        return None
    line = (
        (addr.get("line") if isinstance(addr.get("line"), str) else None)
        or (store.location or "")
    ).strip()
    if len(line) < 8:
        return None
    state = (addr.get("state") if isinstance(addr.get("state"), str) else None) or ""
    if not state:
        lowered = line.casefold()
        state = next((s for s in _KNOWN_STATES if s.casefold() in lowered), "Lagos")
    city = (addr.get("city") if isinstance(addr.get("city"), str) else None) or state
    recipient = (store.store_name or "MartsPlaza Store").strip()[:100]
    if len(recipient) < 2:
        recipient = "MartsPlaza Store"
    return {
        "recipient": recipient,
        "phone": raw_phone,
        "line": line[:300],
        "city": city[:100],
        "state": state[:100],
        "country": "NG",
    }


def _default_profile_dict(quantity_kind: str = "count", base_unit: str = "item") -> dict:
    mass_kg = {
        "kg": "1",
        "g": "0.001",
        "mg": "0.000001",
        "tonne": "1000",
    }
    weight = (
        mass_kg[base_unit.casefold()]
        if quantity_kind == "measure" and base_unit.casefold() in mass_kg
        else "1"
    )
    return {
        "id": str(uuid5(NAMESPACE_DNS, f"martsplaza.default.{quantity_kind}.{base_unit}")),
        "name": f"Standard {base_unit}",
        "category_id": 1,
        "quantity_kind": quantity_kind,
        "base_unit": base_unit,
        "content_weight_kg_per_base": weight,
        "packs": [
            {
                "capacity": "10" if quantity_kind == "count" else "10.0",
                "tare_weight_kg": "0.200",
                "dimensions_cm": {"length": "30", "width": "25", "height": "15"},
            }
        ],
    }


def read(db, store_id, *, lock=False):
    query = select(ShippingStoreSettings).where(
        ShippingStoreSettings.store_id == store_id
    )
    if lock:
        query = query.with_for_update(read=True).execution_options(
            populate_existing=True
        )
    row = db.scalar(query)
    if row:
        return {
            "revision": row.revision,
            **row.config,
            "default_profile_ids": (row.config or {}).get("default_profile_ids", []),
        }
    from api.v1.app.store.models.store_model import Store

    store = db.get(Store, store_id)
    default_profile = _default_profile_dict("count", "item")
    return {
        "revision": 0,
        "origin": _default_origin(db, store),
        "profiles": [default_profile],
        "assignments": [],
        "default_profile_ids": [default_profile["id"]],
    }


def merchant_view(db, user):
    store = merchant_store(db, user)
    variants = db.execute(
        select(CatalogVariant, CatalogProduct)
        .join(CatalogProduct, CatalogVariant.product_id == CatalogProduct.id)
        .where(CatalogProduct.store_id == store.id)
        .order_by(CatalogProduct.name, CatalogVariant.id)
    ).all()
    return {
        **read(db, store.id),
        "variants": [
            {
                "variant_id": str(v.id),
                "name": p.name
                + " · "
                + (" · ".join(v.attributes.values()) or "Standard"),
                "quantity_kind": p.quantity_kind,
                "base_unit": p.base_unit,
            }
            for v, p in variants
        ],
    }


def update(db, user, body):
    store = merchant_store(db, user)
    db.execute(
        insert(ShippingStoreSettings)
        .values(
            store_id=store.id, revision=0, config=Settings().model_dump(mode="json")
        )
        .on_conflict_do_nothing()
    )
    row = db.get(
        ShippingStoreSettings, store.id, with_for_update=True, populate_existing=True
    )
    profiles = {p.id: p for p in body.profiles}
    for assignment in body.assignments:
        variant = db.get(CatalogVariant, assignment.variant_id)
        product = db.get(CatalogProduct, variant.product_id) if variant else None
        profile = profiles[assignment.profile_id]
        if not product or product.store_id != store.id:
            reject("Choose a product from your store")
        if (product.quantity_kind, product.base_unit) != (
            profile.quantity_kind,
            profile.base_unit,
        ):
            reject(
                "The shipping profile must use this product’s quantity kind and base unit"
            )
    value = body.model_dump(mode="json", exclude={"expected_revision"})
    if row.config != value:
        if row.revision != body.expected_revision:
            reject("Shipping settings changed. Refresh before saving")
        row.config = value
        row.revision += 1
    db.flush()
    return merchant_view(db, user)


def split(profile, quantity, total_minor, *, name, description, line_key):
    """Largest full packs, then smallest fitting remainder; never round content up."""
    remaining = Decimal(quantity)
    if remaining <= 0 or type(total_minor) is not int or total_minor <= 0:
        reject("Shipping needs a valid quantity and current merchandise value")
    packs = sorted(profile.packs, key=lambda p: p.capacity)
    quantities = []
    while remaining > 0:
        if len(quantities) >= 100:
            reject("This quantity exceeds the supported parcel count")
        pack = next((p for p in packs if p.capacity >= remaining), packs[-1])
        content = min(remaining, pack.capacity)
        quantities.append((pack, content))
        remaining -= content
    result, allocated, cumulative = [], 0, Decimal(0)
    for pack, content in quantities:
        cumulative += content
        exact = Fraction(total_minor) * Fraction(cumulative) / Fraction(quantity)
        value = exact.numerator // exact.denominator - allocated
        allocated += value
        if value <= 0:
            reject("Parcel value is too small for a supported shipping quote")
        weight = (
            content * profile.content_weight_kg_per_base + pack.tare_weight_kg
        ).quantize(Decimal("0.001"), rounding=ROUND_CEILING)
        result.append(
            {
                "line_key": line_key,
                "content_quantity": str(content),
                "base_unit": profile.base_unit,
                "profile_id": str(profile.id),
                "capacity": str(pack.capacity),
                "category_id": profile.category_id,
                "dimensions_cm": pack.dimensions_cm.model_dump(mode="json"),
                "package_items": [
                    {
                        "name": name[:100],
                        "description": description[:300],
                        "unit_weight_kg": str(weight),
                        "unit_amount_minor": value,
                        "quantity": 1,
                    }
                ],
            }
        )
    return result


def plan(db, buyer_id, store_id, *, selection=None):
    from api.modules.commerce.service import locked_cart, view

    if selection is None:
        selection = locked_cart(db, buyer_id)
    config = read(db, store_id, lock=True)
    try:
        parsed = Settings.model_validate(
            {k: v for k, v in config.items() if k != "revision"}
        )
    except ValueError:
        reject(
            "The merchant needs to review shipping weights and packing settings. Store pickup may still be available"
        )
    if parsed.origin is None:
        reject(
            "Delivery is unavailable until the merchant confirms a collection address. Store pickup may still be available"
        )
    profiles = {p.id: p for p in parsed.profiles}
    assignments = {str(a.variant_id): a.profile_id for a in parsed.assignments}
    from types import SimpleNamespace

    store_selection = SimpleNamespace(
        revision=selection.revision,
        items=[item for item in selection.items if item["store_id"] == str(store_id)],
    )
    group = next(
        (
            g
            for g in view(db, buyer_id, selection=store_selection)["stores"]
            if g["store_id"] == str(store_id)
        ),
        None,
    )
    if not group or not group["items"]:
        reject("Add items from this store before calculating delivery")
    parcels, lines = [], []
    for item in sorted(group["items"], key=lambda i: i["key"]):
        if item["availability"] != "available":
            reject("Review unavailable items before calculating delivery")
        unit = db.get(CatalogUnit, UUID(item["unit_id"]))
        product = db.get(CatalogProduct, UUID(item["product_id"]))
        if unit is None or product is None:
            reject(
                f"Delivery is not configured for {item['product_name']}. Store pickup may still be available"
            )
        profile = profiles.get(assignments.get(item["variant_id"]))
        if profile is None:
            profile = next(
                (
                    profiles[ident]
                    for ident in parsed.default_profile_ids
                    if (profiles[ident].quantity_kind, profiles[ident].base_unit)
                    == (product.quantity_kind, product.base_unit)
                ),
                None,
            )
        if profile is None and config["revision"] == 0:
            profile = Profile.model_validate(
                _default_profile_dict(product.quantity_kind, product.base_unit)
            )
        if profile is None:
            reject(
                f"Delivery packing is not configured for {item['product_name']}. Store pickup may still be available"
            )
        if (product.quantity_kind, product.base_unit) != (
            profile.quantity_kind,
            profile.base_unit,
        ):
            reject("A product’s shipping profile needs updating before delivery")
        from api.modules.catalog.precision import converted

        quantity = converted(Decimal(item["quantity"]), unit.base_units_per_unit)
        item_parcels = split(
            profile,
            quantity,
            item["total_minor"],
            name=item["product_name"],
            description=item["variant_name"],
            line_key=item["key"],
        )
        parcels.extend(item_parcels)
        lines.append(
            {
                **{
                    k: item[k]
                    for k in (
                        "key",
                        "product_id",
                        "variant_id",
                        "unit_id",
                        "quantity",
                        "total_minor",
                        "agreement_id",
                    )
                },
                "shipping": {
                    "profile": profile.model_dump(mode="json"),
                    "base_units_per_unit": str(unit.base_units_per_unit),
                    "name": item["product_name"],
                    "description": item["variant_name"],
                },
            }
        )
    if len(parcels) > 100:
        reject("This basket exceeds the supported parcel count")
    return {
        "version": 2,
        "settings_revision": config["revision"],
        "origin": parsed.origin.model_dump(mode="json"),
        "lines": lines,
        "parcels": parcels,
    }
