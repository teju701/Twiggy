from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.user import ApiToken, Profile, User


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    """Fetch a user by email (with profile loaded)."""
    stmt = select(User).options(selectinload(User.profile)).where(User.email == email.lower())
    return await session.scalar(stmt)


async def get_user_by_id(session: AsyncSession, user_id: str) -> User | None:
    """Fetch a user by ID (with profile loaded)."""
    stmt = select(User).options(selectinload(User.profile)).where(User.id == user_id)
    return await session.scalar(stmt)


async def get_user_by_token_hash(session: AsyncSession, token_hash: str) -> User | None:
    """Resolve an active, non-expired, non-revoked bearer token hash to its User."""
    now = datetime.now(UTC)
    stmt = (
        select(ApiToken)
        .options(selectinload(ApiToken.user).selectinload(User.profile))
        .where(ApiToken.token_hash == token_hash, ApiToken.revoked_at.is_(None))
    )
    api_token = await session.scalar(stmt)
    if api_token is None:
        return None
    if api_token.expires_at is not None:
        expires_at = (
            api_token.expires_at
            if api_token.expires_at.tzinfo is not None
            else api_token.expires_at.replace(tzinfo=UTC)
        )
        if expires_at <= now:
            return None
    return api_token.user


async def create_user_with_profile(
    session: AsyncSession,
    *,
    email: str,
    password_hash: str,
    is_eval: bool,
    name: str,
    address: str,
    city: str,
    lat: float,
    lng: float,
    diet: str,
    allergens: list[str],
    default_budget_paise: int,
) -> User:
    """Create a User and linked Profile in one transaction."""
    user = User(email=email.lower(), password_hash=password_hash, is_eval=is_eval)
    profile = Profile(
        user=user,
        name=name,
        address=address,
        city=city,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=allergens,
        default_budget_paise=default_budget_paise,
    )
    session.add(user)
    session.add(profile)
    await session.flush()
    return user


async def create_api_token(
    session: AsyncSession,
    *,
    user_id: str,
    token_hash: str,
    label: str = "default",
    expires_at: datetime | None = None,
) -> ApiToken:
    """Persist a hashed bearer token scoped to user_id."""
    token = ApiToken(
        user_id=user_id,
        token_hash=token_hash,
        label=label,
        expires_at=expires_at,
    )
    session.add(token)
    await session.flush()
    return token


async def update_profile(
    session: AsyncSession,
    profile: Profile,
    *,
    name: str | None = None,
    address: str | None = None,
    city: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    default_budget_paise: int | None = None,
) -> Profile:
    """Update mutable fields on a user's profile."""
    if name is not None:
        profile.name = name
    if address is not None:
        profile.address = address
    if city is not None:
        profile.city = city
    if lat is not None:
        profile.lat = lat
    if lng is not None:
        profile.lng = lng
    if diet is not None:
        profile.diet = diet
    if allergens is not None:
        profile.allergens = allergens
    if default_budget_paise is not None:
        profile.default_budget_paise = default_budget_paise
    await session.flush()
    return profile
