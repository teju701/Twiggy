from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.schemas import (
    AuthResponse,
    CreateTokenRequest,
    DietType,
    EvalTokenRequest,
    LoginRequest,
    ProfileOut,
    ProfileUpdateRequest,
    SignupRequest,
    TokenResponse,
)
from app.db import get_db
from app.models.user import User
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/api", tags=["auth"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _to_profile_out(user: User) -> ProfileOut:
    p = user.profile
    return ProfileOut(
        user_id=user.id,
        email=user.email,
        name=p.name,
        address=p.address,
        city=p.city,
        lat=p.lat,
        lng=p.lng,
        diet=p.diet,  # type: ignore[arg-type]
        allergens=list(p.allergens),
        default_budget=p.default_budget_paise // 100,
        default_budget_paise=p.default_budget_paise,
    )


@router.post("/auth/signup", response_model=AuthResponse, status_code=201)
async def signup(payload: SignupRequest, session: DbSession) -> AuthResponse:
    """Register a new user and return a bearer token + profile."""
    try:
        user, token = await auth_service.signup_user(
            session,
            email=payload.email,
            password=payload.password,
            name=payload.name,
            address=payload.address,
            city=payload.city,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget_rupees=payload.default_budget,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AuthResponse(token=token, profile=_to_profile_out(user))


@router.post("/auth/login", response_model=AuthResponse)
async def login(payload: LoginRequest, session: DbSession) -> AuthResponse:
    """Authenticate an existing user and return a bearer token + profile."""
    try:
        user, token = await auth_service.login_user(
            session, email=payload.email, password=payload.password
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AuthResponse(token=token, profile=_to_profile_out(user))


@router.get("/profile", response_model=ProfileOut)
async def get_profile(user: CurrentUser) -> ProfileOut:
    """Return the authenticated user's profile."""
    return _to_profile_out(user)


@router.put("/profile", response_model=ProfileOut)
async def update_profile(
    payload: ProfileUpdateRequest, user: CurrentUser, session: DbSession
) -> ProfileOut:
    """Update the authenticated user's profile."""
    try:
        await auth_service.update_user_profile(
            session,
            user,
            name=payload.name,
            address=payload.address,
            city=payload.city,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget_rupees=payload.default_budget,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_profile_out(user)


@router.post("/tokens", response_model=TokenResponse, status_code=201)
async def create_personal_token(
    payload: CreateTokenRequest, user: CurrentUser, session: DbSession
) -> TokenResponse:
    """Issue an additional personal MCP bearer token for the authenticated user."""
    token = await auth_service.issue_personal_token(session, user, label=payload.label)
    return TokenResponse(token=token)


@router.post("/eval/token", response_model=TokenResponse, status_code=201)
async def create_eval_token(payload: EvalTokenRequest, session: DbSession) -> TokenResponse:
    """Create a fresh isolated user with the given profile and return its MCP bearer token."""
    try:
        _, token = await auth_service.create_eval_user_token(
            session,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            budget_rupees=payload.budget,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return TokenResponse(token=token)


_DIET_TYPE = DietType
