from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.genie import run_genie_turn, run_genie_turn_stream
from app.api.deps import get_current_user
from app.db.models import ChatSession, User
from app.db.session import get_db
from app.schemas import ChatRequest

router = APIRouter(tags=["genie-chat"])


def _extract_raw_token(authorization: str | None, token: str | None) -> str:
    raw = (authorization or token or "").strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    return raw


@router.get("/api/chat/sessions")
async def list_chat_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.scalars(
            select(ChatSession)
            .where(ChatSession.user_id == user.id)
            .order_by(ChatSession.updated_at.desc())
            .limit(20)
        )
    ).all()
    return {
        "ok": True,
        "sessions": [
            {
                "session_id": s.id,
                "title": s.title,
                "message_count": len(s.messages or []),
                "updated_at": s.updated_at.isoformat(),
            }
            for s in rows
        ],
    }


@router.get("/api/chat/sessions/{session_id}")
async def get_chat_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sess = await db.scalar(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
    )
    if not sess:
        raise HTTPException(status_code=404, detail={"error": "SESSION_NOT_FOUND", "message": "Chat session not found."})
    return {
        "ok": True,
        "session_id": sess.id,
        "title": sess.title,
        "messages": list(sess.messages or []),
        "pending_confirmation_id": sess.pending_confirmation_id,
    }


def _unwrap_exception(exc: BaseException) -> str:
    """Extract clean leaf error messages from anyio/TaskGroup ExceptionGroup wrappers (Py 3.10+)."""
    sub_excs = getattr(exc, "exceptions", None)
    if isinstance(sub_excs, (tuple, list)) and sub_excs:
        parts = [_unwrap_exception(sub) for sub in sub_excs]
        unique = list(dict.fromkeys(p for p in parts if p))
        return "; ".join(unique) if unique else str(exc)
    return str(exc) or type(exc).__name__


@router.post("/api/chat")
async def chat_sync(
    payload: ChatRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    raw_token = _extract_raw_token(authorization, token)
    asgi_app = getattr(request.app.state, "asgi_app", request.app)
    try:
        res = await run_genie_turn(
            db,
            user,
            raw_token,
            asgi_app,
            message=payload.message,
            session_id=payload.session_id,
            weather_hint=payload.weather_hint,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": "AGENT_UPSTREAM_ERROR", "message": _unwrap_exception(exc)},
        ) from exc
    return {"ok": True, **res}


@router.post("/api/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw_token = _extract_raw_token(authorization, token)
    asgi_app = getattr(request.app.state, "asgi_app", request.app)

    async def sse_gen():
        try:
            async for evt in run_genie_turn_stream(
                db,
                user,
                raw_token,
                asgi_app,
                message=payload.message,
                session_id=payload.session_id,
                weather_hint=payload.weather_hint,
            ):
                yield f"event: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err = {"type": "error", "message": _unwrap_exception(exc)}
            yield f"event: error\ndata: {json.dumps(err)}\n\n"

    return StreamingResponse(
        sse_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
