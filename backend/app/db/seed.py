from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import func, select

from app.config import DATA_SEED_DIR
from app.db.models import AuthToken, Dish, Restaurant, User, utcnow
from app.db.session import AsyncSessionLocal, Base, engine
from app.guardrails import normalize_allergens, sanitize_merchant_text

CITY_DEFAULTS = {
    "Bengaluru": {"lat": 12.9680, "lng": 77.5871, "address": "100 Feet Road, Indiranagar, Bengaluru"},
    "Mumbai": {"lat": 19.0590, "lng": 72.8782, "address": "Linking Road, Bandra West, Mumbai"},
    "Delhi": {"lat": 28.6225, "lng": 77.2146, "address": "Connaught Place, New Delhi"},
    "Hyderabad": {"lat": 17.3892, "lng": 78.4804, "address": "Road No. 12, Banjara Hills, Hyderabad"},
    "Chennai": {"lat": 13.0689, "lng": 80.2747, "address": "Nungambakkam High Rd, Chennai"},
    "Pune": {"lat": 18.5116, "lng": 73.8745, "address": "Lane 7, Koregaon Park, Pune"},
}

CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "pune": "Pune",
    "poona": "Pune",
}


def normalize_city(city: str | None) -> str:
    if not city:
        return "Bengaluru"
    c = city.strip()
    return CITY_ALIASES.get(c.lower(), c)


def city_default_geo(city: str) -> dict:
    norm = normalize_city(city)
    return CITY_DEFAULTS.get(norm, CITY_DEFAULTS["Bengaluru"])


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if not stored or "$" not in stored:
        return False
    salt, hex_digest = stored.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return secrets.compare_digest(dk.hex(), hex_digest)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def init_and_seed() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        count = await db.scalar(select(func.count()).select_from(Restaurant))
        if count and count > 0:
            return

        restaurants_raw = json.loads((DATA_SEED_DIR / "restaurants.json").read_text(encoding="utf-8"))
        dishes_raw = json.loads((DATA_SEED_DIR / "dishes.json").read_text(encoding="utf-8"))

        for r in restaurants_raw:
            safe_desc, had_inj = sanitize_merchant_text(r.get("description", ""))
            db.add(
                Restaurant(
                    id=r["id"],
                    name=r["name"],
                    city=r["city"],
                    cuisine=r["cuisine"],
                    raw_description=r.get("description", ""),
                    safe_description=safe_desc,
                    has_injection=had_inj,
                    lat=float(r["lat"]),
                    lng=float(r["lng"]),
                    rating=float(r["rating"]),
                    open_hours=r["open_hours"],
                    is_open=bool(r["is_open"]),
                    price_band=int(r.get("price_band", 2)),
                )
            )

        for d in dishes_raw:
            db.add(
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"],
                    jain_friendly=bool(d["jain_friendly"]),
                    spice_level=int(d["spice_level"]),
                    allergens=normalize_allergens(d.get("allergens", [])),
                    price=int(d["price"]),
                    prep_minutes=int(d["prep_minutes"]),
                    rating=float(d["rating"]),
                )
            )

        # Seed a default demo account for instant web-app exploration.
        demo_exists = await db.scalar(select(User).where(User.email == "demo@twiggy.in"))
        if not demo_exists:
            geo = city_default_geo("Bengaluru")
            demo_user = User(
                id=f"usr_{uuid.uuid4().hex[:12]}",
                email="demo@twiggy.in",
                name="Aarav (Demo)",
                password_hash=hash_password("twiggy123"),
                diet="veg",
                allergens=["peanut"],
                city="Bengaluru",
                address=geo["address"],
                lat=geo["lat"],
                lng=geo["lng"],
                default_budget=500,
                is_eval=False,
            )
            db.add(demo_user)
            await db.flush()
            db.add(
                AuthToken(
                    token_hash=hash_token("twiggy-demo-token"),
                    user_id=demo_user.id,
                    label="demo",
                    expires_at=utcnow() + timedelta(days=365),
                )
            )

        await db.commit()


if __name__ == "__main__":
    asyncio.run(init_and_seed())
    print("Database initialized and seeded.")
