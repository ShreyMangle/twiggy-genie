from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)
    name: str = Field(default="Twiggy User", max_length=120)
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    address: Optional[str] = None
    default_budget: int = Field(default=500, ge=50, le=50000)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    diet: Optional[str] = None
    allergens: Optional[list[str]] = None
    city: Optional[str] = None
    address: Optional[str] = None
    default_budget: Optional[int] = Field(default=None, ge=50, le=50000)
    lat: Optional[float] = None
    lng: Optional[float] = None


class EvalTokenRequest(BaseModel):
    diet: Optional[str] = Field(default="veg")
    allergens: Optional[list[str]] = Field(default_factory=list)
    city: Optional[str] = Field(default="Bengaluru")
    budget: Optional[int] = Field(default=None, ge=50, le=50000)
    default_budget: Optional[int] = Field(default=None, ge=50, le=50000)
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    name: Optional[str] = None

    @field_validator("allergens", mode="before")
    @classmethod
    def _coerce_allergens(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return v


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=100)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=100)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class CancelOrderRequest(BaseModel):
    reason: Optional[str] = None


class CreateGroupOrderRequest(BaseModel):
    restaurant_id: Optional[str] = None
    title: str = Field(default="Group Feast", max_length=120)


class AddGroupItemRequest(BaseModel):
    participant_name: str = Field(default="Friend", min_length=1, max_length=80)
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    session_id: Optional[str] = None
    weather_hint: Optional[str] = None


# Typed output models for MCP tools (M3 typed schemas)
class DishInfo(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    rating: float


class RestaurantSearchItem(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    can_order: bool
    distance_km: float
    travel_minutes: int
    estimated_eta_minutes: Optional[int] = None
    min_safe_dish_price: Optional[int] = None
    safe_matching_dish_count: int = 0
    matching_safe_dishes: list[DishInfo] = Field(default_factory=list)
    status_note: Optional[str] = None


class SearchRestaurantsOutput(BaseModel):
    ok: bool = True
    city: str
    applied_profile_guardrails: dict
    count: int
    restaurants: list[RestaurantSearchItem]
    fuzzy_match_note: Optional[str] = None
    blocked_matches_note: Optional[str] = None
    alternative_suggestions_note: Optional[str] = None


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    can_order: bool
    distance_km: float
    travel_minutes: int


class GetMenuOutput(BaseModel):
    ok: bool = True
    restaurant: RestaurantSummary
    applied_profile_guardrails: dict
    dishes: list[DishInfo]
    excluded_unsafe_count: int
    closed_notice: Optional[str] = None
    excluded_matching_query: Optional[list[str]] = None


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int
    added_by: str = "You"


class CartOutput(BaseModel):
    ok: bool = True
    empty: bool
    restaurant: Optional[dict] = None
    items: list[CartItemOut]
    item_count: int
    subtotal: int
    delivery_fee: int = 0
    total: int
    eta_minutes: int
    delivery_address: str
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    cart_hash: Optional[str] = None


class PreviewOrderOutput(BaseModel):
    ok: bool = True
    confirmation_id: str
    expires_at: str
    restaurant: Optional[dict] = None
    items: list[CartItemOut]
    subtotal: int
    delivery_fee: int = 0
    total: int
    eta_minutes: int
    delivery_address: str
    exceeds_default_budget: bool
    requires_high_value_confirmation: bool
    high_value_warning: Optional[str] = None


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    added_by: str = "You"


class OrderEventOut(BaseModel):
    status: str
    note: str
    timestamp: str


class OrderOutput(BaseModel):
    ok: bool = True
    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    total_amount: int
    eta_minutes: int
    delivery_address: str
    placed_at: str
    updated_at: str
    cancelled_at: Optional[str] = None
    items: list[OrderItemOut]
    timeline: list[OrderEventOut]


class UserContextOutput(BaseModel):
    ok: bool = True
    profile: dict
    preferences: dict
    context: dict
