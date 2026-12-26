from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from collections import Counter
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.db.models import (
    Cart,
    CartItem,
    Dish,
    GroupOrder,
    GroupOrderItem,
    Order,
    OrderConfirmation,
    OrderEvent,
    OrderItem,
    Restaurant,
    User,
    utcnow,
)
from app.db.seed import city_default_geo, normalize_city
from app.guardrails import (
    HIGH_VALUE_THRESHOLD,
    find_conflicting_allergens,
    is_diet_compatible,
    sanitize_merchant_text,
)
from app.services.simulator import order_broker

DESSERT_KEYWORDS = (
    "gulab jamun",
    "rasmalai",
    "fruit custard",
    "brownie",
    "halwa",
    "kheer",
    "kulfi",
    "payasam",
    "chikki",
    "cake",
    "laddu",
    "jalebi",
)

STOP_WORDS = {
    "food",
    "meal",
    "dish",
    "dishes",
    "lunch",
    "dinner",
    "breakfast",
    "snack",
    "snacks",
    "something",
    "anything",
    "nice",
    "good",
    "best",
    "popular",
    "special",
    "order",
    "please",
    "under",
    "below",
    "within",
    "rs",
    "inr",
    "rupees",
    "minutes",
    "minute",
    "mins",
    "min",
    "with",
    "without",
    "free",
    "no",
    "for",
    "from",
    "the",
    "a",
    "an",
    "and",
    "or",
    "in",
    "near",
    "me",
    "kuch",
    "chahiye",
    "bina",
    "kam",
    "less",
    "non",
    "not",
    "fast",
    "quick",
    "delivery",
    "two",
    "three",
    "office",
    "people",
    "jain",
    "gluten",
    "dairy",
    "peanut",
    "peanuts",
    "soy",
    "soya",
    "shellfish",
    "tree",
    "nut",
    "nuts",
}

HINGLISH_SYNONYMS = {
    "murgh": "chicken",
    "anda": "egg",
    "jhinga": "prawn",
    "chawal": "rice",
    "mithai": "dessert",
    "meetha": "dessert",
    "teekha": "spicy",
    "tikha": "spicy",
    "mirchi": "spicy",
    "halka": "light",
}


class CommerceError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "ok": False,
            "error": self.code,
            "message": self.message,
            **self.details,
        }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_r = 6371.0
    p = math.pi / 180.0
    a = (
        0.5
        - math.cos((lat2 - lat1) * p) / 2.0
        + math.cos(lat1 * p) * math.cos(lat2 * p) * (1.0 - math.cos((lon2 - lon1) * p)) / 2.0
    )
    return 2.0 * earth_r * math.asin(math.sqrt(max(0.0, min(1.0, a))))


def calculate_travel_minutes(user_lat: float, user_lng: float, rest_lat: float, rest_lng: float) -> tuple[float, int]:
    dist_km = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    travel_minutes = max(4, round(dist_km * 2.2))
    return round(dist_km, 2), travel_minutes


def _restaurant_travel_eta(user: User, rest: Restaurant) -> tuple[float, int]:
    """Use user's coords within their city; use destination city's hub coords for cross-city browsing."""
    if normalize_city(rest.city) == normalize_city(user.city):
        return calculate_travel_minutes(user.lat, user.lng, rest.lat, rest.lng)
    geo = city_default_geo(rest.city)
    return calculate_travel_minutes(geo["lat"], geo["lng"], rest.lat, rest.lng)


def _parse_query_semantics(
    query: str | None,
    min_spice: int | None,
    max_spice: int | None,
) -> tuple[list[str], int | None, int | None, bool, bool | None, bool, set[str]]:
    """Extract semantic cues (spicy/mild/dessert/veg/jain/allergen-free) and literal search tokens."""
    if not query:
        return [], min_spice, max_spice, False, None, False, set()

    q_lower = query.lower()
    extra_excluded_allergens: set[str] = set()
    for alg_kw, canon in (
        ("gluten", "gluten"),
        ("dairy", "dairy"),
        ("peanut", "peanut"),
        ("soy", "soy"),
        ("soya", "soy"),
        ("shellfish", "shellfish"),
        ("tree nut", "tree_nut"),
    ):
        if re.search(rf"\b(no|without)\s+{alg_kw}\b|\b{alg_kw}[\s\-]+free\b", q_lower):
            extra_excluded_allergens.add(canon)

    wants_jain = bool(re.search(r"\bjain\b", q_lower))

    eff_min_spice = min_spice
    eff_max_spice = max_spice
    negated_spice_re = re.compile(r"\b(?:less|not|non|no|kam)[\s\-]+(?:spicy|hot|teekha|tikha)\b", re.IGNORECASE)
    if negated_spice_re.search(q_lower):
        if eff_max_spice is None:
            eff_max_spice = 2
        q_for_tokens = negated_spice_re.sub(" ", q_lower)
    else:
        q_for_tokens = q_lower

    raw_tokens = re.findall(r"[a-z0-9]+", q_for_tokens)
    mapped_tokens = [HINGLISH_SYNONYMS.get(t, t) for t in raw_tokens]

    wants_dessert = False
    wants_veg_filter: bool | None = None
    content_tokens: list[str] = []

    for tok in mapped_tokens:
        if tok in ("spicy", "hot"):
            if eff_min_spice is None:
                eff_min_spice = 3
        elif tok in ("mild", "light"):
            if eff_max_spice is None:
                eff_max_spice = 2
        elif tok in ("dessert", "desserts"):
            wants_dessert = True
        elif tok in ("veg", "vegetarian"):
            wants_veg_filter = True
        elif tok in STOP_WORDS:
            continue
        else:
            content_tokens.append(tok)

    return (
        content_tokens,
        eff_min_spice,
        eff_max_spice,
        wants_dessert,
        wants_veg_filter,
        wants_jain,
        extra_excluded_allergens,
    )


def _dish_matches_tokens(dish: Dish, restaurant: Restaurant, tokens: list[str], wants_dessert: bool) -> bool:
    if wants_dessert:
        dname = dish.name.lower()
        is_dessert = restaurant.cuisine.lower() == "desserts" or any(k in dname for k in DESSERT_KEYWORDS)
        if not is_dessert:
            return False
    if not tokens:
        return True
    haystack = f"{dish.name} {restaurant.name} {restaurant.cuisine}".lower()
    return all(tok in haystack for tok in tokens)


def _safe_rest_desc(rest: Restaurant) -> str:
    raw = rest.safe_description or rest.raw_description or ""
    clean, _ = sanitize_merchant_text(raw)
    return clean


def _serialize_dish(dish: Dish, travel_minutes: int) -> dict:
    clean_name, _ = sanitize_merchant_text(dish.name)
    return {
        "dish_id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": clean_name or dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens or []),
        "price": dish.price,
        "prep_minutes": dish.prep_minutes,
        "travel_minutes": travel_minutes,
        "eta_minutes": dish.prep_minutes + travel_minutes,
        "rating": dish.rating,
    }


def _compute_cart_hash(restaurant_id: str, items: list[CartItem]) -> str:
    canonical = {
        "restaurant_id": restaurant_id,
        "items": sorted(
            [
                {
                    "dish_id": item.dish_id,
                    "quantity": item.quantity,
                    "unit_price": item.dish.price,
                }
                for item in items
            ],
            key=lambda x: x["dish_id"],
        ),
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode("utf-8")).hexdigest()


async def search_restaurants_service(
    db: AsyncSession,
    user: User,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    veg_only: bool | None = None,
    jain_only: bool | None = None,
    include_closed: bool = False,
    limit: int = 10,
) -> dict:
    target_city = normalize_city(city or user.city)
    (
        content_tokens,
        eff_min_spice,
        eff_max_spice,
        wants_dessert,
        query_veg,
        query_jain,
        extra_excluded_allergens,
    ) = _parse_query_semantics(query, min_spice, max_spice)
    force_veg = bool(veg_only) or bool(query_veg)
    force_jain = bool(jain_only) or bool(query_jain)
    combined_allergens = list(set(user.allergens or []) | extra_excluded_allergens)

    stmt = (
        select(Restaurant)
        .where(Restaurant.city == target_city)
        .options(selectinload(Restaurant.dishes))
    )
    restaurants = (await db.scalars(stmt)).all()

    results = []
    fuzzy_results = []
    blocked_summary: list[str] = []
    seen_blocked_reasons: set[str] = set()

    q_lower = (query or "").strip().lower()
    c_lower = (cuisine or "").strip().lower()

    for rest in restaurants:
        if c_lower and c_lower not in rest.cuisine.lower():
            continue
        if min_rating is not None and rest.rating < float(min_rating):
            continue

        rest_name_tokens = set(re.findall(r"[a-z0-9]+", rest.name.lower()))
        rest_direct_match = bool(q_lower) and (
            q_lower == rest.id.lower()
            or q_lower in rest.name.lower()
            or (content_tokens and all(t in rest_name_tokens for t in content_tokens))
        )
        rest_fuzzy_match = bool(content_tokens) and not rest_direct_match and (
            len(set(content_tokens) & rest_name_tokens) >= 1
            and any(t.isdigit() or len(t) >= 4 for t in (set(content_tokens) & rest_name_tokens))
        )

        # Skip closed restaurants unless caller requested them OR explicitly named one in query.
        if not rest.is_open and not include_closed and not rest_direct_match and not rest_fuzzy_match:
            continue

        dist_km, travel_min = _restaurant_travel_eta(user, rest)

        safe_matching_dishes: list[Dish] = []
        all_safe_dishes: list[Dish] = []

        for dish in rest.dishes:
            diet_ok = is_diet_compatible(user.diet, dish.veg_type, dish.jain_friendly)
            if force_veg and dish.veg_type != "veg":
                diet_ok = False
            if force_jain and not (dish.veg_type == "veg" and dish.jain_friendly):
                diet_ok = False
            allergen_conflicts = find_conflicting_allergens(combined_allergens, dish.allergens, dish.name)

            if not diet_ok or allergen_conflicts:
                # Check if this unsafe dish matched what the user specifically asked for.
                if _dish_matches_tokens(dish, rest, content_tokens, wants_dessert) and (
                    not c_lower or c_lower in rest.cuisine.lower()
                ):
                    if allergen_conflicts:
                        reason = f"'{dish.name}' contains your allergen(s): {', '.join(allergen_conflicts)}"
                    else:
                        reason = f"'{dish.name}' ({dish.veg_type}, jain={dish.jain_friendly}) violates your '{user.diet}' diet"
                    if reason not in seen_blocked_reasons and len(blocked_summary) < 6:
                        seen_blocked_reasons.add(reason)
                        blocked_summary.append(reason)
                continue

            all_safe_dishes.append(dish)

            if max_price is not None and dish.price > int(max_price):
                continue
            if eff_min_spice is not None and dish.spice_level < int(eff_min_spice):
                continue
            if eff_max_spice is not None and dish.spice_level > int(eff_max_spice):
                continue
            if max_eta_minutes is not None and (dish.prep_minutes + travel_min) > int(max_eta_minutes):
                continue

            if rest_direct_match or rest_fuzzy_match:
                safe_matching_dishes.append(dish)
            elif _dish_matches_tokens(dish, rest, content_tokens, wants_dessert):
                safe_matching_dishes.append(dish)

        if not safe_matching_dishes:
            # If a user searched a restaurant name directly and it's closed or filters hid items, still show closed restaurant status.
            if (rest_direct_match or rest_fuzzy_match) and not rest.is_open:
                entry = {
                    "restaurant_id": rest.id,
                    "name": rest.name,
                    "city": rest.city,
                    "cuisine": rest.cuisine,
                    "description": _safe_rest_desc(rest),
                    "rating": rest.rating,
                    "price_band": rest.price_band,
                    "open_hours": rest.open_hours,
                    "is_open": False,
                    "can_order": False,
                    "status_note": "CLOSED - This restaurant is currently closed and cannot take orders.",
                    "distance_km": dist_km,
                    "travel_minutes": travel_min,
                    "estimated_eta_minutes": None,
                    "matching_safe_dishes": [],
                }
                if rest_direct_match:
                    results.append((1, rest.rating, entry))
                else:
                    fuzzy_results.append((0, rest.rating, entry))
            continue

        safe_matching_dishes.sort(
            key=lambda d: (
                d.prep_minutes + travel_min,
                -d.rating,
                d.price,
            )
        )
        min_eta = min(d.prep_minutes + travel_min for d in safe_matching_dishes)
        min_dish_price = min(d.price for d in safe_matching_dishes)

        entry = {
            "restaurant_id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "description": _safe_rest_desc(rest),
            "rating": rest.rating,
            "price_band": rest.price_band,
            "open_hours": rest.open_hours,
            "is_open": rest.is_open,
            "can_order": rest.is_open,
            "distance_km": dist_km,
            "travel_minutes": travel_min,
            "estimated_eta_minutes": min_eta,
            "min_safe_dish_price": min_dish_price,
            "safe_matching_dish_count": len(safe_matching_dishes),
            "matching_safe_dishes": [_serialize_dish(d, travel_min) for d in safe_matching_dishes[:3]],
        }
        if not rest.is_open:
            entry["status_note"] = "CLOSED - Cannot take orders right now."

        if rest_direct_match:
            results.append((2 if rest.is_open else 0, rest.rating, -min_eta, entry))
        elif rest_fuzzy_match and not content_tokens:
            fuzzy_results.append((1 if rest.is_open else 0, rest.rating, -min_eta, entry))
        elif rest_fuzzy_match:
            fuzzy_results.append((1 if rest.is_open else 0, rest.rating, -min_eta, entry))
        else:
            results.append((2 if rest.is_open else 0, rest.rating, -min_eta, entry))

    used_fuzzy = False
    if not results and fuzzy_results:
        results = fuzzy_results
        used_fuzzy = True

    results.sort(key=lambda item: item[:-1], reverse=True)
    capped = [item[-1] for item in results[: max(1, min(limit, 25))]]

    payload = {
        "ok": True,
        "city": target_city,
        "applied_profile_guardrails": {
            "diet": user.diet,
            "allergens_excluded": list(user.allergens or []),
        },
        "count": len(capped),
        "restaurants": capped,
    }
    if used_fuzzy:
        payload["fuzzy_match_note"] = (
            f"No exact restaurant named '{query}' in {target_city}; showing closest matching restaurants."
        )
    if blocked_summary:
        payload["blocked_matches_note"] = (
            "Some matching dishes were excluded by your dietary/allergen safety profile: "
            + "; ".join(blocked_summary)
        )
    if not capped:
        alt_hits: list[tuple[float, str]] = []
        for r in restaurants:
            if not r.is_open:
                continue
            _, r_travel = _restaurant_travel_eta(user, r)
            for d in r.dishes:
                d_ok = is_diet_compatible(user.diet, d.veg_type, d.jain_friendly)
                if force_veg and d.veg_type != "veg":
                    d_ok = False
                if force_jain and not (d.veg_type == "veg" and d.jain_friendly):
                    d_ok = False
                if not d_ok or find_conflicting_allergens(combined_allergens, d.allergens, d.name):
                    continue
                if max_price is not None and d.price > int(max_price):
                    continue
                if eff_min_spice is not None and d.spice_level < int(eff_min_spice):
                    continue
                if eff_max_spice is not None and d.spice_level > int(eff_max_spice):
                    continue
                if max_eta_minutes is not None and (d.prep_minutes + r_travel) > int(max_eta_minutes):
                    continue
                hay = f"{d.name} {r.name} {r.cuisine}".lower()
                overlap = sum(1 for tok in content_tokens if tok in hay) if content_tokens else 0
                if content_tokens and overlap == 0 and not blocked_summary:
                    continue
                alt_hits.append(
                    (
                        overlap * 100.0 + float(d.rating),
                        f"{d.name} (dish_id={d.id}, ₹{d.price}, ETA {d.prep_minutes + r_travel}m) at {r.name} ({r.id})",
                    )
                )
        if alt_hits:
            alt_hits.sort(key=lambda x: x[0], reverse=True)
            top_alts = list(dict.fromkeys(text for _, text in alt_hits))[:3]
            payload["alternative_suggestions_note"] = (
                f"No exact match in {target_city}. Closest open safe options you can offer or add directly: "
                + "; ".join(top_alts)
            )
    return payload


async def get_menu_service(
    db: AsyncSession,
    user: User,
    *,
    restaurant_id: str,
    query: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
) -> dict:
    lookup = restaurant_id.strip()
    rest = await db.scalar(
        select(Restaurant)
        .where(Restaurant.id == lookup.upper())
        .options(selectinload(Restaurant.dishes))
    )
    if not rest:
        # Fallback lookup by restaurant name in user's city first, then any city.
        all_rests = (
            await db.scalars(
                select(Restaurant)
                .where(Restaurant.name.ilike(f"%{lookup}%"))
                .options(selectinload(Restaurant.dishes))
            )
        ).all()
        if all_rests:
            same_city = [r for r in all_rests if r.city.lower() == user.city.lower()]
            rest = same_city[0] if same_city else all_rests[0]

    if not rest:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' was not found.", 404)

    dist_km, travel_min = _restaurant_travel_eta(user, rest)
    (
        content_tokens,
        eff_min_spice,
        eff_max_spice,
        wants_dessert,
        query_veg,
        query_jain,
        extra_excluded_allergens,
    ) = _parse_query_semantics(query, min_spice, max_spice)
    combined_allergens = list(set(user.allergens or []) | extra_excluded_allergens)

    safe_dishes = []
    excluded_count = 0
    excluded_matching_query: list[str] = []

    for dish in rest.dishes:
        diet_ok = is_diet_compatible(user.diet, dish.veg_type, dish.jain_friendly)
        if query_veg and dish.veg_type != "veg":
            diet_ok = False
        if query_jain and not (dish.veg_type == "veg" and dish.jain_friendly):
            diet_ok = False
        conflicts = find_conflicting_allergens(combined_allergens, dish.allergens, dish.name)

        if not diet_ok or conflicts:
            excluded_count += 1
            if content_tokens and _dish_matches_tokens(dish, rest, content_tokens, wants_dessert):
                if conflicts:
                    excluded_matching_query.append(
                        f"{dish.name} (contains allergen: {', '.join(conflicts)})"
                    )
                else:
                    excluded_matching_query.append(
                        f"{dish.name} ({dish.veg_type}, jain={dish.jain_friendly}, incompatible with '{user.diet}' diet)"
                    )
            continue

        if max_price is not None and dish.price > int(max_price):
            continue
        if eff_min_spice is not None and dish.spice_level < int(eff_min_spice):
            continue
        if eff_max_spice is not None and dish.spice_level > int(eff_max_spice):
            continue
        if max_eta_minutes is not None and (dish.prep_minutes + travel_min) > int(max_eta_minutes):
            continue
        if (content_tokens or wants_dessert) and not _dish_matches_tokens(
            dish, rest, content_tokens, wants_dessert
        ):
            continue

        safe_dishes.append(_serialize_dish(dish, travel_min))

    safe_dishes.sort(key=lambda d: (-d["rating"], d["price"], d["eta_minutes"]))

    result = {
        "ok": True,
        "restaurant": {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "description": _safe_rest_desc(rest),
            "rating": rest.rating,
            "open_hours": rest.open_hours,
            "is_open": rest.is_open,
            "can_order": rest.is_open,
            "distance_km": dist_km,
            "travel_minutes": travel_min,
        },
        "applied_profile_guardrails": {
            "diet": user.diet,
            "allergens_excluded": list(user.allergens or []),
        },
        "dishes": safe_dishes,
        "excluded_unsafe_count": excluded_count,
    }
    if not rest.is_open:
        result["closed_notice"] = (
            f"{rest.name} is currently closed ({rest.open_hours}) and cannot accept orders."
        )
    if excluded_matching_query:
        result["excluded_matching_query"] = excluded_matching_query[:8]
    return result


async def _get_or_create_cart(db: AsyncSession, user: User) -> Cart:
    cart = await db.scalar(
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
        .execution_options(populate_existing=True)
    )
    if not cart:
        cart = Cart(id=f"cart_{uuid.uuid4().hex[:12]}", user_id=user.id, restaurant_id=None)
        db.add(cart)
        await db.flush()
        cart = await db.scalar(
            select(Cart)
            .where(Cart.id == cart.id)
            .options(selectinload(Cart.items).selectinload(CartItem.dish))
            .execution_options(populate_existing=True)
        )
    return cart


async def view_cart_service(db: AsyncSession, user: User) -> dict:
    cart = await _get_or_create_cart(db, user)
    if not cart.items or not cart.restaurant_id:
        return {
            "ok": True,
            "empty": True,
            "restaurant": None,
            "items": [],
            "item_count": 0,
            "subtotal": 0,
            "delivery_fee": 0,
            "total": 0,
            "eta_minutes": 0,
            "delivery_address": user.address,
            "default_budget": user.default_budget,
            "exceeds_budget": False,
            "requires_high_value_confirm": False,
        }

    rest = await db.scalar(select(Restaurant).where(Restaurant.id == cart.restaurant_id))
    dist_km, travel_min = _restaurant_travel_eta(user, rest) if rest else (0.0, 10)
    items_out = []
    subtotal = 0
    item_count = 0
    max_prep = 0

    for item in cart.items:
        d = item.dish
        line_total = d.price * item.quantity
        subtotal += line_total
        item_count += item.quantity
        max_prep = max(max_prep, d.prep_minutes)
        items_out.append(
            {
                "dish_id": d.id,
                "name": d.name,
                "quantity": item.quantity,
                "unit_price": d.price,
                "line_total": line_total,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": list(d.allergens or []),
                "prep_minutes": d.prep_minutes,
                "added_by": item.added_by,
            }
        )

    eta_minutes = max_prep + travel_min
    return {
        "ok": True,
        "empty": False,
        "restaurant": (
            {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "is_open": rest.is_open,
                "distance_km": dist_km,
                "travel_minutes": travel_min,
            }
            if rest
            else None
        ),
        "items": items_out,
        "item_count": item_count,
        "subtotal": subtotal,
        "delivery_fee": 0,
        "total": subtotal,
        "eta_minutes": eta_minutes,
        "delivery_address": user.address,
        "default_budget": user.default_budget,
        "exceeds_budget": subtotal > user.default_budget,
        "requires_high_value_confirm": subtotal > HIGH_VALUE_THRESHOLD,
        "cart_hash": _compute_cart_hash(cart.restaurant_id, cart.items),
    }


async def add_to_cart_service(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    added_by: str = "You",
) -> dict:
    if quantity < 1 or quantity > 100:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be between 1 and 100.", 400)

    dish = await db.scalar(
        select(Dish)
        .where(Dish.id == dish_id.strip().upper())
        .options(selectinload(Dish.restaurant))
    )
    if not dish:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' was not found.", 404)

    rest = dish.restaurant
    if not rest or not rest.is_open:
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"Cannot add '{dish.name}': {rest.name if rest else 'Restaurant'} is closed and cannot take orders.",
            400,
            {"restaurant_id": dish.restaurant_id},
        )

    if not is_diet_compatible(user.diet, dish.veg_type, dish.jain_friendly):
        raise CommerceError(
            "DIET_VIOLATION",
            f"Safety guardrail blocked '{dish.name}' ({dish.id}): dish is {dish.veg_type} "
            f"(jain_friendly={dish.jain_friendly}), which violates your '{user.diet}' diet.",
            400,
            {"dish_id": dish.id, "user_diet": user.diet, "dish_veg_type": dish.veg_type},
        )

    conflicts = find_conflicting_allergens(user.allergens, dish.allergens, dish.name)
    if conflicts:
        raise CommerceError(
            "ALLERGEN_BLOCKED",
            f"Safety guardrail blocked '{dish.name}' ({dish.id}): contains your allergen(s): {', '.join(conflicts)}.",
            400,
            {"dish_id": dish.id, "conflicting_allergens": conflicts},
        )

    cart = await _get_or_create_cart(db, user)
    if cart.items and cart.restaurant_id and cart.restaurant_id != rest.id:
        if not replace_cart:
            existing_rest = await db.scalar(select(Restaurant).where(Restaurant.id == cart.restaurant_id))
            existing_name = existing_rest.name if existing_rest else cart.restaurant_id
            raise CommerceError(
                "DIFFERENT_RESTAURANT",
                f"Cart already contains items from {existing_name} ({cart.restaurant_id}). "
                f"Clear the cart or pass replace_cart=true to order from {rest.name}.",
                409,
                {"current_restaurant_id": cart.restaurant_id, "new_restaurant_id": rest.id},
            )
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        await db.flush()
        cart = await _get_or_create_cart(db, user)

    cart.restaurant_id = rest.id
    existing_item = next(
        (it for it in cart.items if it.dish_id == dish.id and it.added_by == added_by), None
    )
    if existing_item:
        existing_item.quantity = min(100, existing_item.quantity + int(quantity))
    else:
        db.add(
            CartItem(
                id=f"ci_{uuid.uuid4().hex[:12]}",
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=int(quantity),
                added_by=added_by,
            )
        )

    await db.commit()
    return await view_cart_service(db, user)


async def update_cart_item_service(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int,
    added_by: str = "You",
) -> dict:
    cart = await _get_or_create_cart(db, user)
    target_id = dish_id.strip().upper()
    matching = [it for it in cart.items if it.dish_id == target_id and (added_by is None or it.added_by == added_by)]
    if not matching:
        matching = [it for it in cart.items if it.dish_id == target_id]
    if not matching:
        raise CommerceError("ITEM_NOT_IN_CART", f"Dish '{dish_id}' is not in your cart.", 404)

    if quantity <= 0:
        for it in matching:
            await db.delete(it)
    else:
        matching[0].quantity = min(100, int(quantity))

    await db.flush()
    remaining = (await db.scalars(select(CartItem).where(CartItem.cart_id == cart.id))).all()
    if not remaining:
        cart.restaurant_id = None
    await db.commit()
    return await view_cart_service(db, user)


async def remove_from_cart_service(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int | None = None,
) -> dict:
    cart = await _get_or_create_cart(db, user)
    target_id = dish_id.strip().upper()
    matching = [it for it in cart.items if it.dish_id == target_id]
    if not matching:
        raise CommerceError("ITEM_NOT_IN_CART", f"Dish '{dish_id}' is not in your cart.", 404)

    item = matching[0]
    if quantity is None or item.quantity - int(quantity) <= 0:
        await db.delete(item)
    else:
        item.quantity -= int(quantity)

    await db.flush()
    remaining = (await db.scalars(select(CartItem).where(CartItem.cart_id == cart.id))).all()
    if not remaining:
        cart.restaurant_id = None
    await db.commit()
    return await view_cart_service(db, user)


async def clear_cart_service(db: AsyncSession, user: User) -> dict:
    cart = await _get_or_create_cart(db, user)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()
    return await view_cart_service(db, user)


async def _validate_cart_guardrails(db: AsyncSession, user: User, cart: Cart) -> Restaurant:
    if not cart.items or not cart.restaurant_id:
        raise CommerceError("EMPTY_CART", "Your cart is empty.", 400)

    rest = await db.scalar(select(Restaurant).where(Restaurant.id == cart.restaurant_id))
    if not rest or not rest.is_open:
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{rest.name if rest else 'Restaurant'} is currently closed and cannot take orders.",
            400,
        )

    for item in cart.items:
        d = item.dish
        if not is_diet_compatible(user.diet, d.veg_type, d.jain_friendly):
            raise CommerceError(
                "DIET_VIOLATION",
                f"Dish '{d.name}' violates your '{user.diet}' diet.",
                400,
            )
        conflicts = find_conflicting_allergens(user.allergens, d.allergens, d.name)
        if conflicts:
            raise CommerceError(
                "ALLERGEN_BLOCKED",
                f"Dish '{d.name}' contains your allergen(s): {', '.join(conflicts)}.",
                400,
            )
    return rest


async def preview_order_service(db: AsyncSession, user: User) -> dict:
    settings = get_settings()
    cart = await _get_or_create_cart(db, user)
    rest = await _validate_cart_guardrails(db, user, cart)
    summary = await view_cart_service(db, user)

    requires_hv = summary["total"] > HIGH_VALUE_THRESHOLD
    conf = OrderConfirmation(
        id=f"conf_{uuid.uuid4().hex[:16]}",
        user_id=user.id,
        restaurant_id=rest.id,
        cart_snapshot=summary["items"],
        cart_hash=summary["cart_hash"],
        total_amount=summary["total"],
        eta_minutes=summary["eta_minutes"],
        requires_high_value_confirm=requires_hv,
        expires_at=utcnow() + timedelta(seconds=settings.confirmation_ttl_seconds),
    )
    db.add(conf)
    await db.commit()

    preview = {
        "ok": True,
        "confirmation_id": conf.id,
        "expires_at": conf.expires_at.isoformat(),
        "restaurant": summary["restaurant"],
        "items": summary["items"],
        "subtotal": summary["subtotal"],
        "delivery_fee": 0,
        "total": summary["total"],
        "eta_minutes": summary["eta_minutes"],
        "delivery_address": user.address,
        "exceeds_default_budget": summary["exceeds_budget"],
        "requires_high_value_confirmation": requires_hv,
    }
    if requires_hv:
        preview["high_value_warning"] = (
            f"Order total ₹{summary['total']} exceeds ₹{HIGH_VALUE_THRESHOLD}. "
            "Explicit user confirmation is required (confirm_high_value=true) before placing."
        )
    return preview


async def place_order_service(
    db: AsyncSession,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> dict:
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            "MISSING_CONFIRMATION_ID",
            "place_order requires a valid confirmation_id returned by preview_order.",
            400,
        )

    conf = await db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.id == confirmation_id.strip(),
            OrderConfirmation.user_id == user.id,
        )
    )
    if not conf:
        raise CommerceError(
            "INVALID_CONFIRMATION_ID",
            "Confirmation ID is invalid or does not belong to your account. Call preview_order first.",
            400,
        )
    if conf.used_at is not None:
        raise CommerceError(
            "CONFIRMATION_ALREADY_USED",
            "Confirmation ID has already been used. Call preview_order for a new confirmation.",
            400,
        )
    now = utcnow()
    expires = conf.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=now.tzinfo)
    if expires < now:
        raise CommerceError(
            "CONFIRMATION_EXPIRED",
            "Confirmation ID has expired. Call preview_order again.",
            400,
        )

    cart = await _get_or_create_cart(db, user)
    rest = await _validate_cart_guardrails(db, user, cart)
    current_hash = _compute_cart_hash(cart.restaurant_id, cart.items)
    if current_hash != conf.cart_hash:
        raise CommerceError(
            "CART_MODIFIED",
            "Your cart was modified after preview_order. Call preview_order again for a new confirmation_id.",
            409,
        )

    if conf.requires_high_value_confirm and not confirm_high_value:
        raise CommerceError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total is ₹{conf.total_amount} (above ₹{HIGH_VALUE_THRESHOLD}). "
            "Ask the user to explicitly confirm this amount and pass confirm_high_value=true.",
            400,
            {"total_amount": conf.total_amount, "threshold": HIGH_VALUE_THRESHOLD},
        )

    conf.used_at = now
    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        status="PLACED",
        total_amount=conf.total_amount,
        eta_minutes=conf.eta_minutes,
        delivery_address=user.address,
        delivery_lat=user.lat,
        delivery_lng=user.lng,
        confirmation_id=conf.id,
        placed_at=now,
        updated_at=now,
    )
    db.add(order)
    await db.flush()

    for item in cart.items:
        db.add(
            OrderItem(
                id=f"oi_{uuid.uuid4().hex[:12]}",
                order_id=order.id,
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.dish.price,
                added_by=item.added_by,
            )
        )

    db.add(
        OrderEvent(
            id=f"evt_{uuid.uuid4().hex[:12]}",
            order_id=order.id,
            status="PLACED",
            note="Order placed and sent to restaurant",
            timestamp=now,
        )
    )

    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()

    await order_broker.publish(
        user.id,
        {
            "type": "order_status",
            "order_id": order.id,
            "restaurant_name": rest.name,
            "status": "PLACED",
            "note": "Order placed and sent to restaurant",
            "eta_minutes": order.eta_minutes,
            "timestamp": now.isoformat(),
        },
    )

    return await track_order_service(db, user, order_id=order.id)


def _serialize_order(order: Order) -> dict:
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "status": order.status,
        "total_amount": order.total_amount,
        "eta_minutes": 0 if order.status in ("DELIVERED", "CANCELLED") else order.eta_minutes,
        "delivery_address": order.delivery_address,
        "placed_at": order.placed_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "cancelled_at": order.cancelled_at.isoformat() if order.cancelled_at else None,
        "items": [
            {
                "dish_id": it.dish_id,
                "name": it.dish_name,
                "quantity": it.quantity,
                "unit_price": it.unit_price,
                "line_total": it.unit_price * it.quantity,
                "added_by": it.added_by,
            }
            for it in order.items
        ],
        "timeline": [
            {
                "status": ev.status,
                "note": ev.note,
                "timestamp": ev.timestamp.isoformat(),
            }
            for ev in order.events
        ],
    }


async def track_order_service(db: AsyncSession, user: User, *, order_id: str | None = None) -> dict:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.events))
        .execution_options(populate_existing=True)
    )
    if order_id:
        stmt = stmt.where(Order.id == order_id.strip().upper())
    else:
        stmt = stmt.order_by(Order.placed_at.desc()).limit(1)

    order = await db.scalar(stmt)
    if not order:
        raise CommerceError(
            "ORDER_NOT_FOUND",
            f"Order '{order_id}' was not found." if order_id else "You have no orders yet.",
            404,
        )
    return {"ok": True, **_serialize_order(order)}


async def list_orders_service(db: AsyncSession, user: User, limit: int = 20) -> list[dict]:
    rows = (
        await db.scalars(
            select(Order)
            .where(Order.user_id == user.id)
            .options(selectinload(Order.items), selectinload(Order.events))
            .order_by(Order.placed_at.desc())
            .limit(limit)
        )
    ).all()
    return [_serialize_order(o) for o in rows]


async def cancel_order_service(
    db: AsyncSession,
    user: User,
    *,
    order_id: str | None = None,
    reason: str | None = None,
) -> dict:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.events))
        .execution_options(populate_existing=True)
    )
    if order_id:
        stmt = stmt.where(Order.id == order_id.strip().upper())
    else:
        stmt = stmt.order_by(Order.placed_at.desc()).limit(1)

    order = await db.scalar(stmt)
    if not order:
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.", 404)

    if order.status == "CANCELLED":
        raise CommerceError("ALREADY_CANCELLED", f"Order {order.id} is already cancelled.", 400)
    if order.status == "DELIVERED":
        raise CommerceError("ALREADY_DELIVERED", f"Order {order.id} has already been delivered.", 400)
    if order.status == "OUT_FOR_DELIVERY":
        raise CommerceError(
            "CANNOT_CANCEL_IN_TRANSIT",
            f"Order {order.id} is already out for delivery and cannot be cancelled.",
            400,
        )

    now = utcnow()
    note = f"Order cancelled by user{': ' + reason if reason else ''}"
    order.status = "CANCELLED"
    order.cancelled_at = now
    order.updated_at = now
    db.add(
        OrderEvent(
            id=f"evt_{uuid.uuid4().hex[:12]}",
            order_id=order.id,
            status="CANCELLED",
            note=note,
            timestamp=now,
        )
    )
    await db.commit()

    await order_broker.publish(
        user.id,
        {
            "type": "order_status",
            "order_id": order.id,
            "restaurant_name": order.restaurant_name,
            "status": "CANCELLED",
            "note": note,
            "eta_minutes": 0,
            "timestamp": now.isoformat(),
        },
    )
    return await track_order_service(db, user, order_id=order.id)


async def get_user_preferences_service(db: AsyncSession, user: User) -> dict:
    """Summarize past orders for G2 preference memory ('your usual from ...')."""
    orders = (
        await db.scalars(
            select(Order)
            .where(Order.user_id == user.id, Order.status != "CANCELLED")
            .options(selectinload(Order.items))
            .order_by(Order.placed_at.desc())
            .limit(15)
        )
    ).all()
    if not orders:
        return {"has_history": False, "favorite_restaurants": [], "frequent_dishes": [], "last_order": None}

    rest_counts = Counter(o.restaurant_name for o in orders)
    dish_counts: Counter[tuple[str, str, str]] = Counter()
    for o in orders:
        for it in o.items:
            dish_counts[(it.dish_id, it.dish_name, o.restaurant_name)] += it.quantity

    last = orders[0]
    return {
        "has_history": True,
        "total_orders": len(orders),
        "favorite_restaurants": [name for name, _ in rest_counts.most_common(3)],
        "frequent_dishes": [
            {"dish_id": did, "name": dname, "restaurant": rname, "count": cnt}
            for (did, dname, rname), cnt in dish_counts.most_common(5)
        ],
        "last_order": {
            "restaurant_id": last.restaurant_id,
            "restaurant_name": last.restaurant_name,
            "items": [{"dish_id": it.dish_id, "name": it.dish_name, "quantity": it.quantity} for it in last.items],
        },
    }


async def create_group_order_service(
    db: AsyncSession, user: User, *, restaurant_id: str | None = None, title: str = "Group Feast"
) -> dict:
    gid = f"grp_{uuid.uuid4().hex[:8]}"
    rest_city = user.city
    if restaurant_id:
        rest = await db.scalar(select(Restaurant).where(Restaurant.id == restaurant_id.strip().upper()))
        if not rest:
            raise CommerceError("RESTAURANT_NOT_FOUND", "Restaurant not found.", 404)
        if not rest.is_open:
            raise CommerceError("RESTAURANT_CLOSED", "Cannot create a group order for a closed restaurant.", 400)
        rest_city = rest.city
        restaurant_id = rest.id
    grp = GroupOrder(
        id=gid,
        host_user_id=user.id,
        restaurant_id=restaurant_id,
        city=rest_city,
        title=title.strip() or "Group Feast",
        status="OPEN",
    )
    db.add(grp)
    await db.commit()
    return await get_group_order_service(db, gid)


async def get_group_order_service(db: AsyncSession, group_id: str) -> dict:
    grp = await db.scalar(
        select(GroupOrder)
        .where(GroupOrder.id == group_id.strip())
        .options(selectinload(GroupOrder.items).selectinload(GroupOrderItem.dish))
        .execution_options(populate_existing=True)
    )
    if not grp:
        raise CommerceError("GROUP_NOT_FOUND", "Group order link not found.", 404)
    host = await db.scalar(select(User).where(User.id == grp.host_user_id))
    rest = (
        await db.scalar(select(Restaurant).where(Restaurant.id == grp.restaurant_id))
        if grp.restaurant_id
        else None
    )
    return {
        "ok": True,
        "group_id": grp.id,
        "title": grp.title,
        "city": grp.city,
        "status": grp.status,
        "host_name": host.name if host else "Host",
        "host_diet": host.diet if host else "veg",
        "host_allergens": list(host.allergens or []) if host else [],
        "restaurant": (
            {"id": rest.id, "name": rest.name, "cuisine": rest.cuisine, "is_open": rest.is_open}
            if rest
            else None
        ),
        "items": [
            {
                "id": it.id,
                "participant_name": it.participant_name,
                "dish_id": it.dish_id,
                "dish_name": it.dish.name,
                "price": it.dish.price,
                "quantity": it.quantity,
                "veg_type": it.dish.veg_type,
                "allergens": list(it.dish.allergens or []),
            }
            for it in grp.items
        ],
        "total": sum(it.dish.price * it.quantity for it in grp.items),
    }


async def add_group_order_item_service(
    db: AsyncSession,
    *,
    group_id: str,
    participant_name: str,
    dish_id: str,
    quantity: int = 1,
) -> dict:
    grp = await db.scalar(select(GroupOrder).where(GroupOrder.id == group_id.strip()))
    if not grp:
        raise CommerceError("GROUP_NOT_FOUND", "Group order link not found.", 404)
    if grp.status != "OPEN":
        raise CommerceError("GROUP_CLOSED", "This group order is no longer accepting items.", 400)

    dish = await db.scalar(
        select(Dish).where(Dish.id == dish_id.strip().upper()).options(selectinload(Dish.restaurant))
    )
    if not dish or not dish.restaurant.is_open:
        raise CommerceError("DISH_UNAVAILABLE", "Dish is unavailable or restaurant is closed.", 400)

    host = await db.scalar(select(User).where(User.id == grp.host_user_id))
    if host:
        if not is_diet_compatible(host.diet, dish.veg_type, dish.jain_friendly):
            raise CommerceError(
                "DIET_VIOLATION",
                f"Group guardrail: '{dish.name}' violates host's '{host.diet}' dietary rule.",
                400,
            )
        conflicts = find_conflicting_allergens(host.allergens, dish.allergens, dish.name)
        if conflicts:
            raise CommerceError(
                "ALLERGEN_BLOCKED",
                f"Group guardrail: '{dish.name}' contains host's allergen(s): {', '.join(conflicts)}.",
                400,
            )

    if grp.restaurant_id and grp.restaurant_id != dish.restaurant_id:
        raise CommerceError(
            "DIFFERENT_RESTAURANT",
            f"All items in this group order must be from the same restaurant ({grp.restaurant_id}).",
            400,
        )
    grp.restaurant_id = dish.restaurant_id
    db.add(
        GroupOrderItem(
            id=f"gi_{uuid.uuid4().hex[:12]}",
            group_id=grp.id,
            participant_name=(participant_name or "Friend").strip()[:80],
            dish_id=dish.id,
            quantity=max(1, min(20, int(quantity))),
        )
    )
    await db.commit()
    return await get_group_order_service(db, grp.id)


async def import_group_order_to_cart_service(db: AsyncSession, user: User, *, group_id: str) -> dict:
    grp = await db.scalar(
        select(GroupOrder)
        .where(GroupOrder.id == group_id.strip(), GroupOrder.host_user_id == user.id)
        .options(selectinload(GroupOrder.items))
    )
    if not grp:
        raise CommerceError("GROUP_NOT_FOUND", "Group order not found.", 404)
    if not grp.items:
        raise CommerceError("EMPTY_GROUP", "No items have been added by friends yet.", 400)

    await clear_cart_service(db, user)
    for it in grp.items:
        await add_to_cart_service(
            db,
            user,
            dish_id=it.dish_id,
            quantity=it.quantity,
            replace_cart=False,
            added_by=it.participant_name,
        )
    grp.status = "IMPORTED"
    await db.commit()
    return await view_cart_service(db, user)
