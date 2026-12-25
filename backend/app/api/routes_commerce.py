from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user
from app.db.models import Order, User
from app.db.session import get_db
from app.schemas import (
    AddGroupItemRequest,
    AddToCartRequest,
    CancelOrderRequest,
    CreateGroupOrderRequest,
    PlaceOrderRequest,
    UpdateCartItemRequest,
)
from app.services.commerce import (
    CommerceError,
    add_group_order_item_service,
    add_to_cart_service,
    cancel_order_service,
    clear_cart_service,
    create_group_order_service,
    get_group_order_service,
    get_menu_service,
    get_user_preferences_service,
    import_group_order_to_cart_service,
    list_orders_service,
    place_order_service,
    preview_order_service,
    remove_from_cart_service,
    search_restaurants_service,
    track_order_service,
    update_cart_item_service,
    view_cart_service,
)
from app.services.simulator import advance_order_once, format_sse, order_broker

router = APIRouter(tags=["commerce"])

CITY_WEATHER = {
    "Bengaluru": {"temp_c": 22, "condition": "Cool evening breeze", "suggestion": "Hot spicy masala dosa or soup"},
    "Mumbai": {"temp_c": 29, "condition": "Coastal rain showers", "suggestion": "Crisp street snacks & warm biryani"},
    "Delhi": {"temp_c": 18, "condition": "Crisp winter air", "suggestion": "Warm North Indian curries & paneer"},
    "Hyderabad": {"temp_c": 27, "condition": "Pleasant evening", "suggestion": "Signature Hyderabadi biryani"},
    "Chennai": {"temp_c": 30, "condition": "Warm coastal breeze", "suggestion": "Light South Indian tiffin or cooling dessert"},
    "Pune": {"temp_c": 23, "condition": "Mild breezy hills", "suggestion": "Hot kadai paneer or street chaat"},
}


def get_contextual_weather_time(city: str) -> dict:
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    hour = ist_now.hour
    if 5 <= hour < 11:
        meal_slot = "Breakfast"
    elif 11 <= hour < 16:
        meal_slot = "Lunch"
    elif 16 <= hour < 19:
        meal_slot = "Evening Snacks"
    elif 19 <= hour < 23:
        meal_slot = "Dinner"
    else:
        meal_slot = "Late Night"

    weather = CITY_WEATHER.get(city, CITY_WEATHER["Bengaluru"])
    return {
        "ist_time": ist_now.strftime("%H:%M IST"),
        "meal_slot": meal_slot,
        "weather": weather,
    }


def _raise_http(exc: CommerceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.to_dict())


@router.get("/api/restaurants")
async def search_restaurants(
    query: Optional[str] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    veg_only: Optional[bool] = None,
    jain_only: Optional[bool] = None,
    include_closed: bool = False,
    limit: int = Query(default=10, ge=1, le=25),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await search_restaurants_service(
        db,
        user,
        query=query,
        city=city,
        cuisine=cuisine,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        veg_only=veg_only,
        jain_only=jain_only,
        include_closed=include_closed,
        limit=limit,
    )


@router.get("/api/restaurants/{restaurant_id}/menu")
async def get_menu(
    restaurant_id: str,
    query: Optional[str] = None,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await get_menu_service(
            db,
            user,
            restaurant_id=restaurant_id,
            query=query,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            max_eta_minutes=max_eta_minutes,
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.get("/api/cart")
async def get_cart(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await view_cart_service(db, user)


@router.post("/api/cart/items")
async def add_cart_item(
    payload: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await add_to_cart_service(
            db,
            user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            replace_cart=payload.replace_cart,
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.patch("/api/cart/items/{dish_id}")
async def patch_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await update_cart_item_service(db, user, dish_id=dish_id, quantity=payload.quantity)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.delete("/api/cart/items/{dish_id}")
async def delete_cart_item(
    dish_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await remove_from_cart_service(db, user, dish_id=dish_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.delete("/api/cart")
async def clear_cart(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await clear_cart_service(db, user)


@router.post("/api/orders/preview")
async def preview_order(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await preview_order_service(db, user)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/api/orders")
async def place_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await place_order_service(
            db,
            user,
            confirmation_id=payload.confirmation_id,
            confirm_high_value=payload.confirm_high_value,
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.get("/api/orders")
async def list_orders(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    orders = await list_orders_service(db, user)
    return {"ok": True, "orders": orders}


@router.get("/api/orders/stream")
async def stream_order_updates(user: User = Depends(get_current_user)):
    """SSE endpoint pushing live order lifecycle transitions to the browser."""
    q = order_broker.subscribe(user.id)

    async def event_generator():
        try:
            yield format_sse("connected", {"user_id": user.id})
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield format_sse("order_status", msg)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            order_broker.unsubscribe(user.id, q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@router.get("/api/orders/{order_id}")
async def track_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await track_order_service(db, user, order_id=order_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/api/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    payload: Optional[CancelOrderRequest] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await cancel_order_service(
            db, user, order_id=order_id, reason=payload.reason if payload else None
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/api/orders/{order_id}/advance")
async def advance_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    order = await db.scalar(
        select(Order)
        .where(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.events))
    )
    if not order:
        raise HTTPException(status_code=404, detail={"error": "ORDER_NOT_FOUND", "message": "Order not found."})
    advanced = await advance_order_once(db, order)
    return {"ok": True, "advanced": advanced, **(await track_order_service(db, user, order_id=order.id))}


@router.get("/api/preferences")
async def get_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    prefs = await get_user_preferences_service(db, user)
    context = get_contextual_weather_time(user.city)
    return {"ok": True, "preferences": prefs, "context": context}


@router.post("/api/group-orders")
async def create_group_order(
    payload: CreateGroupOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await create_group_order_service(
            db, user, restaurant_id=payload.restaurant_id, title=payload.title
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.get("/api/group-orders/{group_id}")
async def get_group_order(group_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        return await get_group_order_service(db, group_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.get("/api/group-orders/{group_id}/catalog")
async def get_group_order_catalog(group_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    """Safe dish catalog for friends joining a group-order link (enforces host guardrails)."""
    try:
        grp = await get_group_order_service(db, group_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc

    from app.db.models import GroupOrder

    grp_row = await db.scalar(select(GroupOrder).where(GroupOrder.id == group_id.strip()))
    host = await db.scalar(select(User).where(User.id == grp_row.host_user_id))
    if grp.get("restaurant"):
        menu = await get_menu_service(db, host, restaurant_id=grp["restaurant"]["id"])
        return {"ok": True, "group": grp, "restaurant": menu["restaurant"], "dishes": menu["dishes"]}
    rests = await search_restaurants_service(db, host, city=grp["city"], limit=10)
    return {"ok": True, "group": grp, "restaurants": rests["restaurants"]}


@router.post("/api/group-orders/{group_id}/items")
async def add_group_order_item(
    group_id: str,
    payload: AddGroupItemRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await add_group_order_item_service(
            db,
            group_id=group_id,
            participant_name=payload.participant_name,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/api/group-orders/{group_id}/import")
async def import_group_order(
    group_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await import_group_order_to_cart_service(db, user, group_id=group_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc
