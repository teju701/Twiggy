from typing import Any, Literal

from pydantic import BaseModel, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", max_length=120)
    address: str = Field(default="City Centre", max_length=255)
    city: str = Field(default="Bengaluru", max_length=64)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=0)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=0)


class TokenResponse(BaseModel):
    token: str


class ProfileOut(BaseModel):
    user_id: str
    email: str
    name: str
    address: str
    city: str
    lat: float
    lng: float
    diet: DietType
    allergens: list[str]
    default_budget: int
    default_budget_paise: int


class AuthResponse(BaseModel):
    token: str
    profile: ProfileOut


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=64)
    diet: DietType | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, ge=0)


class CreateTokenRequest(BaseModel):
    label: str = Field(default="mcp-client", max_length=64)


class SafeDishPreview(BaseModel):
    id: str
    name: str
    price: int
    price_paise: int
    spice_level: int
    prep_minutes: int
    rating: float


class RestaurantSearchOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    eta_minutes: int
    safe_dish_count: int
    sample_dishes: list[SafeDishPreview]


class DishMenuOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    price_paise: int
    prep_minutes: int
    rating: float
    allowed: bool
    blocked_reasons: list[str]


class RestaurantMenuOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    eta_minutes: int
    dishes: list[DishMenuOut]


class CartItemSetRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(ge=0, le=50)


class PolicyViolationOut(BaseModel):
    code: str
    message: str
    dish_id: str | None = None


class CartPolicyReportOut(BaseModel):
    allowed: bool
    total: int
    total_paise: int
    high_value: bool
    over_budget: bool
    checks_passed: list[str]
    warnings: list[str]
    violations: list[PolicyViolationOut]


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    unit_price_paise: int
    line_total: int
    line_total_paise: int


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    version: int
    items: list[CartItemOut]
    total: int
    total_paise: int
    eta_minutes: int | None
    policy_report: CartPolicyReportOut


class PreviewOrderOut(BaseModel):
    confirmation_id: str
    expires_at: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemOut]
    total: int
    total_paise: int
    eta_minutes: int
    high_value: bool
    warnings: list[str]
    policy_report: CartPolicyReportOut


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=64)
    acknowledge_high_value: bool = False


class OrderTimelineEvent(BaseModel):
    status: str
    occurred_at: str


class OrderOut(BaseModel):
    id: str
    restaurant_id: str
    status: str
    total: int
    total_paise: int
    eta_minutes: int
    items: list[CartItemOut]
    placed_at: str
    cancelled_at: str | None = None
    timeline: list[OrderTimelineEvent]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class ToolTraceOut(BaseModel):
    tool: str
    arguments: dict[str, Any]
    result: dict[str, Any]


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    tool_traces: list[ToolTraceOut]
    session_constraints: dict[str, Any]
    pending_confirmation_id: str | None = None
    awaiting_confirmation: bool = False
    awaiting_high_value_confirmation: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class ChatSessionOut(BaseModel):
    session_id: str
    session_constraints: dict[str, Any]
    pending_confirmation_id: str | None = None
    messages: list[dict[str, Any]]


class UsualItemOut(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    order_count: int
    price: int
