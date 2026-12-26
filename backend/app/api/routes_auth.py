from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas import EvalTokenRequest, LoginRequest, ProfileUpdateRequest, SignupRequest
from app.services.auth import (
    AuthError,
    create_eval_user_and_token,
    login_user,
    serialize_user,
    signup_user,
    update_user_profile,
)

router = APIRouter(tags=["auth"])


@router.post("/api/auth/signup")
async def signup(payload: SignupRequest, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        user, token = await signup_user(
            db,
            email=payload.email,
            password=payload.password,
            name=payload.name,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            address=payload.address,
            default_budget=payload.default_budget,
        )
        return {"ok": True, "token": token, "user": serialize_user(user)}
    except (AuthError, ValueError) as exc:
        code = getattr(exc, "code", "INVALID_INPUT")
        msg = getattr(exc, "message", str(exc))
        status = getattr(exc, "status_code", 400)
        raise HTTPException(status_code=status, detail={"error": code, "message": msg}) from exc


@router.post("/api/auth/login")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        user, token = await login_user(db, email=payload.email, password=payload.password)
        return {"ok": True, "token": token, "user": serialize_user(user)}
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": exc.code, "message": exc.message},
        ) from exc


@router.get("/api/auth/me")
@router.get("/api/profile")
async def get_profile(user: User = Depends(get_current_user)) -> dict:
    return {"ok": True, "user": serialize_user(user)}


@router.patch("/api/auth/me")
@router.patch("/api/profile")
async def patch_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        updated = await update_user_profile(
            db,
            user,
            name=payload.name,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            address=payload.address,
            default_budget=payload.default_budget,
            lat=payload.lat,
            lng=payload.lng,
        )
        return {"ok": True, "user": serialize_user(updated)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": "INVALID_INPUT", "message": str(exc)}) from exc


@router.post("/api/eval/token")
async def create_eval_token(payload: EvalTokenRequest, db: AsyncSession = Depends(get_db)) -> dict:
    """Automated evaluation contract: creates a fresh isolated user + bearer token."""
    try:
        budget = payload.budget if payload.budget is not None else (payload.default_budget or 500)
        user, token = await create_eval_user_and_token(
            db,
            diet=payload.diet or "veg",
            allergens=payload.allergens or [],
            city=payload.city or "Bengaluru",
            budget=budget,
            address=payload.address,
            lat=payload.lat,
            lng=payload.lng,
            name=payload.name,
        )
        return {
            "token": token,
            "user_id": user.id,
            "profile": serialize_user(user),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": "INVALID_PROFILE", "message": str(exc)}) from exc
