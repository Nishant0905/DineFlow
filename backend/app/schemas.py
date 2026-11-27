from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Language = Literal["en-IN", "hi-IN", "kn-IN"]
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
    language: Language = "en-IN"


class ConversationIn(Payload):
    session_id: UUID
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    language: Language = "en-IN"
    source: Literal["text", "local", "browser"] = "text"
    # Confidence is returned by local transcription to let the browser display an editable draft.
    confirmation_confident: bool = False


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
