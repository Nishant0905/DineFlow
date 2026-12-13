from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Every registry language (languages.py). Which ones a customer can use is decided at run time: enabled by the
# restaurant and possible in the configured profile.
Language = Literal["en-IN", "hi-IN", "kn-IN", "ml-IN", "ta-IN", "te-IN", "gu-IN", "mr-IN", "bn-IN", "pa-IN", "od-IN"]
LanguageMode = Language | Literal["auto"]
Instruction = Literal["", "mild", "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney"]
Preparation = Literal["mild", "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney"]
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
    interruption_id: UUID | None = None


class RecordingIn(Payload):
    request_id: UUID
    hold_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{16}$")


class CartAdd(Payload):
    item_id: ItemId
    quantity: Quantity = 1
    instruction: Instruction = ""


class CartChange(Payload):
    quantity: Quantity


class StatusChange(Payload):
    status: Status


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Diet = Literal["veg", "non_veg", "egg"]


Grams = Annotated[float, Field(ge=0, le=1000)]
Quality = Literal["restaurant_verified", "restaurant_estimate", "demo_estimate", "unknown"]
Source = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class Nutrition(Payload):
    """Optional per-serving nutrition (docs/DIETARY_INTELLIGENCE.md). Leave a value out when it is not known: an absent
    value is reported as unknown and never counts as zero or satisfies a limit."""
    serving_size: Annotated[float, Field(gt=0, le=5000)] | None = None
    serving_unit: Literal["g", "ml", "piece", "pieces", "plate", "bowl", "cup", "glass", "serving"] | None = None
    kcal: Annotated[float, Field(ge=0, le=5000)] | None = None
    protein_g: Grams | None = None
    carbs_g: Grams | None = None
    fat_g: Grams | None = None
    fibre_g: Grams | None = None
    sugar_g: Grams | None = None
    sodium_mg: Annotated[float, Field(ge=0, le=20000)] | None = None
    oil_ml: Annotated[float, Field(ge=0, le=500)] | None = None
    quality: Quality = "restaurant_estimate"
    source: Source = ""


CookingMethod = Literal["steamed", "griddled", "deep_fried", "shallow_fried", "grilled", "tandoor", "simmered", "dum",
                        "brewed", "stir_fried", "baked", "mixed", "none"]


class FoodInfo(Payload):
    """Optional ingredient, preparation and dietary facts. Absent = not recorded = unknown (never "free of")."""
    main_ingredients: list[Term] = Field(default_factory=list, max_length=20)
    marinade: list[Term] = Field(default_factory=list, max_length=20)
    sauces: list[Term] = Field(default_factory=list, max_length=20)
    toppings: list[Term] = Field(default_factory=list, max_length=20)
    sides: list[Term] = Field(default_factory=list, max_length=20)
    cooking_method: CookingMethod | None = None
    cooking_medium: Literal["oil", "ghee", "butter", "none", "water"] | None = None
    removable: list[Term] = Field(default_factory=list, max_length=20)
    substitutions: dict[Term, Term] = Field(default_factory=dict, max_length=10)
    fixed: list[Term] = Field(default_factory=list, max_length=20)
    vegan: bool | None = None
    jain: bool | None = None
    jain_on_request: bool | None = None
    dairy: bool | None = None
    lactose: Literal["contains", "trace", "none"] | None = None
    gluten: bool | None = None
    egg: bool | None = None
    potential_allergens: list[Term] = Field(default_factory=list, max_length=15)
    cross_contact: list[Term] = Field(default_factory=list, max_length=15)
    allergen_info: Literal["complete", "partial", "unknown"] = "unknown"
    flour: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    base: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    quality: Quality = "restaurant_estimate"
    source: Source = ""


class AllergyDecision(Payload):
    outcome: Literal["VERIFIED", "REJECTED"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class MenuChange(Payload):
    names: dict[Language, ShortText] | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)] | None = None
    category: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,40}$")] | None = None
    diet: Diet | None = None
    aliases: list[Name] | None = Field(default=None, max_length=30)  # Added to the dish's names; never removed here.
    ingredients: list[Term] | None = Field(default=None, max_length=30)
    allergens: list[Term] | None = Field(default=None, max_length=15)
    customizations: list[Preparation] | None = Field(default=None, max_length=8)
    price_paise: Annotated[int, Field(strict=True, ge=1, le=1_000_000)] | None = None
    available: Annotated[bool, Field(strict=True)] | None = None
    # Recommendation metadata (docs/RECOMMENDATIONS.md). Lists are stored "|"-joined, like the seed data.
    tags: list[Annotated[str, StringConstraints(pattern=r"^(light|filling|spicy|pairs:[a-z0-9-]{1,60})$")]] | None = \
        Field(default=None, max_length=20)
    meal_periods: list[Literal["breakfast", "lunch", "snacks", "dinner"]] | None = Field(default=None, max_length=4)
    # Hard serving schedule, restaurant-local "HH:MM-HH:MM" windows; empty list = whenever the dish is available.
    serving_hours: list[Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")]] \
        | None = Field(default=None, max_length=4)
    # Dietary metadata (docs/DIETARY_INTELLIGENCE.md): sent whole; {} clears it back to "not recorded".
    nutrition: Nutrition | None = None
    food_info: FoodInfo | None = None


class NewDish(Payload):
    """A dish added on the Manage screen (docs/MENU_MANAGEMENT.md). Only the English name, category and price are
    required; everything else improves voice ordering and the customer's information when given."""
    name: Name
    category: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,40}$")]
    price_paise: Annotated[int, Field(strict=True, ge=100, le=1_000_000)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    diet: Diet | None = None
    # Names customers may hear in other languages; a language left out is said with the English name.
    names: dict[Language, Name] = Field(default_factory=dict)
    # Other ways customers say the dish ("lemon soda", "नींबू पानी", "ಮೊಸರನ್ನ"): matched exactly like names.
    aliases: list[Name] = Field(default_factory=list, max_length=30)
    ingredients: list[Term] = Field(default_factory=list, max_length=30)
    allergens: list[Term] = Field(default_factory=list, max_length=15)
    customizations: list[Preparation] = Field(default_factory=list, max_length=8)
    tags: list[Annotated[str, StringConstraints(pattern=r"^(light|filling|spicy)$")]] = Field(default_factory=list,
                                                                                            max_length=3)
    meal_periods: list[Literal["breakfast", "lunch", "snacks", "dinner"]] = Field(default_factory=list, max_length=4)
    available: Annotated[bool, Field(strict=True)] = True
    nutrition: Nutrition | None = None
    food_info: FoodInfo | None = None


class MealPeriod(Payload):
    id: Literal["breakfast", "lunch", "snacks", "dinner"]
    start: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
    end: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class RestaurantSettings(Payload):
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    meal_periods: list[MealPeriod] | None = Field(default=None, max_length=4)
    # Customer languages offered by this restaurant (registry codes). English is always kept.
    languages: list[Language] | None = Field(default=None, max_length=11)


class SessionLanguage(Payload):
    language: LanguageMode


Intent = Literal[
    "ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM", "ASK_PRICE",
    "ASK_INGREDIENTS", "ASK_AVAILABILITY", "ASK_POPULAR", "RECOMMEND_FOOD",
    "COMPARE_DISHES", "GET_TOTAL", "VIEW_CART", "REQUEST_CONFIRMATION",
    "CONFIRM_ORDER", "CANCEL_CONFIRMATION", "CANCEL_ORDER", "CHECK_ORDER_STATUS", "UNKNOWN_INTENT",
    "CLEAR_CART", "SHOW_MENU", "FILTER_BUDGET", "FILTER_CATEGORY", "FILTER_VEGETARIAN",
    "FILTER_NON_VEGETARIAN", "REQUEST_HELP", "GREETING", "SMALL_TALK", "CALL_STAFF",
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
    semantic_only: bool = False  # Only the meaning layer (not the lexical rules) supports this cart edit.


class SynthesisIn(Payload):
    language: Language
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
    session_id: UUID | None = None  # Optional: lets the Intelligence Inspector attribute the voice.


class DeviceIn(Payload):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    table_number: int | None = Field(default=None, strict=True, ge=1, le=999)
    language: LanguageMode = "auto"


class DeviceChange(Payload):
    table_number: int | None = Field(default=None, strict=True, ge=1, le=999)
    language: LanguageMode | None = None


class DeviceGesture(Payload):
    request_id: UUID
    gesture: Literal["confirm_triple_press", "confirm_button", "cancel_double_press"]
    review_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")] | None = None
    speak: bool = False


Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")]
Password = Annotated[str, StringConstraints(min_length=10, max_length=200)]
StaffRole = Literal["admin", "kitchen", "service"]


class StaffLogin(Payload):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    issue_token: bool = False


class StaffSetup(Payload):
    setup_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    username: Username
    password: Password


class StaffUserIn(Payload):
    username: Username
    password: Password
    role: StaffRole


class StaffUserChange(Payload):
    role: StaffRole | None = None
    active: Annotated[bool, Field(strict=True)] | None = None
    password: Password | None = None
