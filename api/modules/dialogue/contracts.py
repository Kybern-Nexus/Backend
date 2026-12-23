"""Provider-neutral interpretation contracts. No arbitrary model actions."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_INPUT_BYTES = 24000
MAX_OUTPUT_BYTES = 4096


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Message(Input):
    speaker: Literal["buyer", "seller", "system", "pricepal"]
    text: str = Field(max_length=8000)


class PublicOffer(Input):
    total_minor: int = Field(gt=0)
    currency: Literal["NGN"]
    issuer: Literal["pricepal", "seller"]
    expires_at: datetime
    conditions: str = Field(max_length=1000)


class Context(Input):
    store_name: str = Field(max_length=150)
    product_name: str = Field(max_length=150)
    product_description: str = Field(default="", max_length=3000)
    variant_name: str = Field(max_length=1000)
    quantity: str = Field(max_length=40)
    unit_name: str = Field(max_length=40)
    latest_buyer_text: str = Field(min_length=1, max_length=8000)
    history: tuple[Message, ...] = Field(default=(), max_length=20)
    current_offer: PublicOffer | None = None
    listed_total_minor: int | None = Field(default=None, gt=0)
    pending_offer_minor: int | None = Field(default=None, gt=0)
    store_fulfilment: str = Field(default="", max_length=600)
    available_variants: str = Field(default="", max_length=1000)
    available_stock: str = Field(default="", max_length=80)
    return_policy_summary: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def bounded(self):
        if len(self.model_dump_json().encode()) > MAX_INPUT_BYTES:
            raise ValueError("Model context exceeds the bounded input budget")
        return self


class Extraction(Input):
    """Typed provider fields before irrelevant extraction is discarded."""

    intent: Literal[
        "ask_price",
        "make_offer",
        "acceptance_clear",
        "acceptance_ambiguous",
        "request_seller",
        "product_question",
        "explanation_question",
        "other",
    ]
    evidence_text: str | None = Field(default=None, min_length=1, max_length=500)
    price_text: str | None = Field(default=None, max_length=40)
    price_basis: Literal["selection_total", "per_unit", "uncertain"] = "uncertain"
    certainty: Literal["clear", "uncertain"] = "uncertain"


class Interpretation(Extraction):
    """Scoped internal interpretation; unused extraction is never authority."""

    @model_validator(mode="after")
    def price_scope(self):
        if self.intent != "make_offer" and self.price_text is not None:
            raise ValueError("Only a price proposal can contain a quoted amount")
        if self.intent != "product_question" and self.evidence_text is not None:
            raise ValueError("Only product questions may cite listing evidence")
        return self


class Proposal(Input):
    # Proposals are not executed commands, consent, approval or acceptance.
    next_step: Literal[
        "evaluate_price",
        "clarify",
        "prepare_summary",
        "ask_wait_consent",
        "continue",
        "answer_product",
        "explain_offer",
    ]
    public_excerpt: str | None = Field(default=None, min_length=1, max_length=500)
    bid_total_minor: int | None = None
    pending_offer_minor: int | None = Field(default=None, gt=0)
    clarification: (
        Literal[
            "confirm_price",
            "confirm_quantity_basis",
            "confirm_acceptance",
            "describe_request",
        ]
        | None
    ) = None
    creates_agreement: Literal[False] = False
    grants_seller_approval: Literal[False] = False
