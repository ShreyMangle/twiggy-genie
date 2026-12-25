from __future__ import annotations

import asyncio
import json
import uuid
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Order, OrderEvent, utcnow
from app.db.session import AsyncSessionLocal

ORDER_LIFECYCLE = [
    ("PLACED", "Order placed and sent to restaurant"),
    ("ACCEPTED", "Restaurant accepted your order"),
    ("PREPARING", "Chef is preparing your dishes fresh"),
    ("OUT_FOR_DELIVERY", "Delivery partner picked up your order"),
    ("DELIVERED", "Order delivered! Enjoy your meal"),
]

NEXT_STAGE = {
    "PLACED": ("ACCEPTED", "Restaurant accepted your order"),
    "ACCEPTED": ("PREPARING", "Chef is preparing your dishes fresh"),
    "PREPARING": ("OUT_FOR_DELIVERY", "Delivery partner picked up your order"),
    "OUT_FOR_DELIVERY": ("DELIVERED", "Order delivered! Enjoy your meal"),
}


class OrderEventBroker:
    """In-memory per-user pub/sub for live order status SSE streams."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict]]] = defaultdict(set)

    def subscribe(self, user_id: str) -> asyncio.Queue[dict]:
        q: asyncio.Queue[dict] = asyncio.Queue(maxsize=100)
        self._subscribers[user_id].add(q)
        return q

    def unsubscribe(self, user_id: str, q: asyncio.Queue[dict]) -> None:
        self._subscribers[user_id].discard(q)
        if not self._subscribers[user_id]:
            self._subscribers.pop(user_id, None)

    async def publish(self, user_id: str, payload: dict) -> None:
        queues = list(self._subscribers.get(user_id, ()))
        for q in queues:
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


order_broker = OrderEventBroker()


def format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def advance_order_once(db: AsyncSession, order: Order) -> bool:
    transition = NEXT_STAGE.get(order.status)
    if not transition:
        return False
    next_status, note = transition
    now = utcnow()
    order.status = next_status
    order.updated_at = now
    event = OrderEvent(
        id=f"evt_{uuid.uuid4().hex[:12]}",
        order_id=order.id,
        status=next_status,
        note=note,
        timestamp=now,
    )
    db.add(event)
    await db.commit()
    await order_broker.publish(
        order.user_id,
        {
            "type": "order_status",
            "order_id": order.id,
            "restaurant_name": order.restaurant_name,
            "status": next_status,
            "note": note,
            "eta_minutes": 0 if next_status == "DELIVERED" else order.eta_minutes,
            "timestamp": now.isoformat(),
        },
    )
    return True


async def simulator_loop(stop_event: asyncio.Event) -> None:
    """Background loop advancing active orders through the lifecycle."""
    settings = get_settings()
    step_seconds = max(2, int(settings.simulator_step_seconds))
    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                cutoff = utcnow() - timedelta(seconds=step_seconds)
                rows = (
                    await db.scalars(
                        select(Order).where(
                            Order.status.in_(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"])
                        )
                    )
                ).all()
                for order in rows:
                    updated = order.updated_at
                    if updated.tzinfo is None:
                        updated = updated.replace(tzinfo=cutoff.tzinfo)
                    if updated <= cutoff:
                        await advance_order_once(db, order)
        except Exception:
            # Never crash the background simulator loop on transient DB contention.
            pass

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            continue
