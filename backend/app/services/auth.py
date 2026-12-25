from __future__ import annotations

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import AuthToken, Cart, CartItem, User, utcnow
from app.db.seed import city_default_geo, hash_password, hash_token, normalize_city, verify_password
from app.guardrails import find_conflicting_allergens, is_diet_compatible, normalize_allergens, normalize_diet


class AuthError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 401):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "diet": user.diet,
        "allergens": list(user.allergens or []),
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "default_budget": user.default_budget,
        "is_eval": user.is_eval,
    }


async def issue_token_for_user(
    db: AsyncSession,
    user: User,
    label: str = "session",
    raw_token: str | None = None,
    ttl_days: int = 30,
) -> str:
    token = raw_token or f"twg_{secrets.token_urlsafe(24)}"
    db.add(
        AuthToken(
            token_hash=hash_token(token),
            user_id=user.id,
            label=label,
            expires_at=utcnow() + timedelta(days=ttl_days),
        )
    )
    await db.flush()
    return token


async def signup_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    name: str = "Twiggy User",
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    address: str | None = None,
    default_budget: int = 500,
) -> tuple[User, str]:
    clean_email = email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == clean_email))
    if existing:
        raise AuthError("EMAIL_EXISTS", "An account with this email already exists.", 409)

    norm_diet = normalize_diet(diet)
    norm_city = normalize_city(city)
    geo = city_default_geo(norm_city)
    user = User(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=clean_email,
        name=name.strip() or "Twiggy User",
        password_hash=hash_password(password),
        diet=norm_diet,
        allergens=normalize_allergens(allergens),
        city=norm_city,
        address=(address or geo["address"]).strip(),
        lat=geo["lat"],
        lng=geo["lng"],
        default_budget=max(50, int(default_budget)),
        is_eval=False,
    )
    db.add(user)
    await db.flush()
    token = await issue_token_for_user(db, user, label="web")
    await db.commit()
    return user, token


async def login_user(db: AsyncSession, *, email: str, password: str) -> tuple[User, str]:
    clean_email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == clean_email))
    if not user or not verify_password(password, user.password_hash):
        raise AuthError("INVALID_CREDENTIALS", "Invalid email or password.", 401)
    token = await issue_token_for_user(db, user, label="web")
    await db.commit()
    return user, token


async def create_eval_user_and_token(
    db: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    name: str | None = None,
) -> tuple[User, str]:
    norm_diet = normalize_diet(diet)
    norm_city = normalize_city(city)
    geo = city_default_geo(norm_city)
    uid = uuid.uuid4().hex[:12]
    user = User(
        id=f"eval_{uid}",
        email=f"eval_{uid}@twiggy.local",
        name=name or f"Eval User ({norm_diet})",
        password_hash="",
        diet=norm_diet,
        allergens=normalize_allergens(allergens),
        city=norm_city,
        address=(address or geo["address"]).strip(),
        lat=float(lat) if lat is not None else geo["lat"],
        lng=float(lng) if lng is not None else geo["lng"],
        default_budget=max(50, int(budget)),
        is_eval=True,
    )
    db.add(user)
    await db.flush()
    token = await issue_token_for_user(db, user, label="eval", ttl_days=7)
    await db.commit()
    return user, token


async def resolve_user_from_token(db: AsyncSession, token: str | None) -> User:
    if not token:
        raise AuthError("MISSING_TOKEN", "Bearer token is required.", 401)
    clean = token.strip()
    if clean.lower().startswith("bearer "):
        clean = clean[7:].strip()
    if not clean:
        raise AuthError("MISSING_TOKEN", "Bearer token is required.", 401)

    auth_row = await db.scalar(select(AuthToken).where(AuthToken.token_hash == hash_token(clean)))
    if not auth_row:
        raise AuthError("INVALID_TOKEN", "Invalid or unknown bearer token.", 401)

    now = utcnow()
    expires = auth_row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=now.tzinfo)
    if expires < now:
        raise AuthError("EXPIRED_TOKEN", "Bearer token has expired.", 401)

    user = await db.scalar(select(User).where(User.id == auth_row.user_id))
    if not user:
        raise AuthError("USER_NOT_FOUND", "Token user no longer exists.", 401)
    return user


async def update_user_profile(
    db: AsyncSession,
    user: User,
    *,
    name: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    city: str | None = None,
    address: str | None = None,
    default_budget: int | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> User:
    if name is not None and name.strip():
        user.name = name.strip()
    if diet is not None:
        user.diet = normalize_diet(diet)
    if allergens is not None:
        user.allergens = normalize_allergens(allergens)
    if city is not None and city.strip():
        new_city = normalize_city(city)
        if new_city != user.city:
            geo = city_default_geo(new_city)
            user.city = new_city
            if address is None:
                user.address = geo["address"]
            if lat is None:
                user.lat = geo["lat"]
            if lng is None:
                user.lng = geo["lng"]
    if address is not None and address.strip():
        user.address = address.strip()
    if lat is not None:
        user.lat = float(lat)
    if lng is not None:
        user.lng = float(lng)
    if default_budget is not None:
        user.default_budget = max(50, int(default_budget))

    # Remove any cart items that now violate the user's updated diet/allergen profile.
    cart = await db.scalar(
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
    )
    if cart and cart.items:
        removed_any = False
        for item in list(cart.items):
            d = item.dish
            if not is_diet_compatible(user.diet, d.veg_type, d.jain_friendly) or find_conflicting_allergens(
                user.allergens, d.allergens, d.name
            ):
                await db.delete(item)
                removed_any = True
        if removed_any:
            await db.flush()
            remaining = (await db.scalars(select(CartItem).where(CartItem.cart_id == cart.id))).all()
            if not remaining:
                cart.restaurant_id = None

    await db.commit()
    await db.refresh(user)
    return user
