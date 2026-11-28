from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Language = Literal["en-IN", "hi-IN", "kn-IN"]
LanguageMode = Language | Literal["auto"]
Instruction = Literal["", "mild", "extra_spicy", "no_onion", "no_sugar"]
Status = Literal["NEW", "ACCEPTED", "PREPARING", "READY", "COMPLETED", "CANCELLED"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ItemId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,60}$")]
Quantity = Annotated[int, Field(strict=True, ge=1, le=20)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionIn(Payload):
    restaurant_id: int = Field(default=1, strict=True, ge=1)
    table_number: int = Field(default=4, strict=True, ge=1, le=999)
    language: LanguageMode = "auto"


class ConversationIn(Payload):
    session_id: UUID
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    language: LanguageMode | None = None
    spoken_language: Language | None = None
    diagnostics: bool = False
    source: Literal["text", "local", "browser"] = "text"
    # Legacy hint is accepted for compatibility. Voice consent requires a server receipt.
    confirmation_confident: bool = False
    confirmation_receipt: str | None = Field(default=None, max_length=100)
    request_id: UUID | None = None


class CartAdd(Payload):
    item_id: ItemId
    quantity: Quantity = 1
    instruction: Instruction = ""


class CartChange(Payload):
    quantity: Quantity


class StatusChange(Payload):
    status: Status


class MenuChange(Payload):
    names: dict[Language, ShortText] | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)] | None = None
    price_paise: Annotated[int, Field(strict=True, ge=1, le=1_000_000)] | None = None
    available: Annotated[bool, Field(strict=True)] | None = None


class SessionLanguage(Payload):
    language: LanguageMode


Intent = Literal[
    "ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM", "ASK_PRICE",
    "ASK_INGREDIENTS", "ASK_AVAILABILITY", "ASK_POPULAR", "RECOMMEND_FOOD",
    "COMPARE_DISHES", "GET_TOTAL", "VIEW_CART", "REQUEST_CONFIRMATION",
    "CONFIRM_ORDER", "CANCEL_CONFIRMATION", "CHECK_ORDER_STATUS", "UNKNOWN_INTENT",
    "CLEAR_CART", "SHOW_MENU", "FILTER_BUDGET", "FILTER_CATEGORY", "FILTER_VEGETARIAN",
    "FILTER_NON_VEGETARIAN", "REQUEST_HELP", "GREETING", "SMALL_TALK",
]


class ProposalFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class RecommendationFilters(ProposalFields):
    vegetarian: bool | None = None
    maximum_price_paise: int | None = Field(default=None, ge=0, le=100_000_000)
    spice_preference: Literal["mild", "extra_spicy"] | None = None
    category: Literal["breakfast", "starters", "mains", "beverages", "desserts"] | None = None


class DishReference(ProposalFields):
    item_id: ItemId
    quantity: Quantity | None = None


class MutationStep(ProposalFields):
    operation: Literal["ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM"]
    references: tuple[DishReference, ...] = Field(min_length=1, max_length=12)
    instruction: Instruction = ""


class ActionProposal(ProposalFields):
    intent: Intent
    language: Language
    filters: RecommendationFilters = Field(default_factory=RecommendationFilters)
    references: tuple[DishReference, ...] = ()
    instruction: Instruction = ""
    requires_clarification: bool = False
    options: tuple[ItemId, ...] = ()
    unresolved_quantity: Quantity | None = None
    needs_quantity: bool = False
    resolves_pending: bool = False
    cheaper: bool = False
    steps: tuple[MutationStep, ...] = Field(default=(), max_length=8)


class SynthesisIn(Payload):
    language: Language
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
