import hashlib
import secrets
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import Profile, User
from app.repositories import user_repo
from app.services.geo import city_center, normalize_city

_hasher = PasswordHasher()

VALID_DIETS = frozenset({"veg", "jain", "eggetarian", "nonveg"})


class AuthError(Exception):
    """Domain error raised for authentication or registration failures."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest of a bearer token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_raw_token() -> str:
    """Generate a cryptographically random bearer token."""
    return f"twg_{secrets.token_urlsafe(32)}"


def _normalize_diet(diet: str) -> str:
    cleaned = diet.strip().lower()
    if cleaned not in VALID_DIETS:
        raise AuthError(
            f"Unsupported diet '{diet}'. Must be one of: {sorted(VALID_DIETS)}",
            status_code=422,
        )
    return cleaned


def _normalize_allergens(allergens: list[str]) -> list[str]:
    return sorted({a.strip().lower() for a in allergens if a.strip()})


async def signup_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    name: str,
    address: str,
    city: str,
    diet: str,
    allergens: list[str],
    default_budget_rupees: int,
) -> tuple[User, str]:
    """Register a new user with profile and return (user, raw_bearer_token)."""
    existing = await user_repo.get_user_by_email(session, email)
    if existing is not None:
        raise AuthError("An account with this email already exists.", status_code=409)

    norm_city = normalize_city(city)
    lat, lng = city_center(norm_city)
    user = await user_repo.create_user_with_profile(
        session,
        email=email,
        password_hash=hash_password(password),
        is_eval=False,
        name=name.strip() or "Twiggy User",
        address=address.strip() or f"{norm_city} Centre",
        city=norm_city,
        lat=lat,
        lng=lng,
        diet=_normalize_diet(diet),
        allergens=_normalize_allergens(allergens),
        default_budget_paise=max(default_budget_rupees, 0) * 100,
    )
    raw_token = generate_raw_token()
    await user_repo.create_api_token(
        session,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        label="web-session",
    )
    await session.commit()
    return user, raw_token


async def login_user(
    session: AsyncSession, *, email: str, password: str
) -> tuple[User, str]:
    """Authenticate an existing user and issue a fresh bearer token."""
    user = await user_repo.get_user_by_email(session, email)
    if user is None or not verify_password(user.password_hash, password):
        raise AuthError("Invalid email or password.", status_code=401)

    raw_token = generate_raw_token()
    await user_repo.create_api_token(
        session,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        label="web-session",
    )
    await session.commit()
    return user, raw_token


async def create_eval_user_token(
    session: AsyncSession,
    *,
    diet: str,
    allergens: list[str],
    city: str,
    budget_rupees: int,
) -> tuple[User, str]:
    """Create a fresh isolated eval user with the requested profile and return its bearer token."""
    norm_city = normalize_city(city)
    lat, lng = city_center(norm_city)
    eval_email = f"eval-{uuid4().hex}@eval.twiggy.local"
    user = await user_repo.create_user_with_profile(
        session,
        email=eval_email,
        password_hash=hash_password(secrets.token_urlsafe(16)),
        is_eval=True,
        name="Eval User",
        address=f"{norm_city} Centre",
        city=norm_city,
        lat=lat,
        lng=lng,
        diet=_normalize_diet(diet),
        allergens=_normalize_allergens(allergens),
        default_budget_paise=max(budget_rupees, 0) * 100,
    )
    raw_token = generate_raw_token()
    await user_repo.create_api_token(
        session,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        label="eval-token",
    )
    await session.commit()
    return user, raw_token


async def authenticate_bearer_token(session: AsyncSession, raw_token: str) -> User | None:
    """Resolve a raw bearer token to its owning User (with Profile loaded)."""
    if not raw_token:
        return None
    return await user_repo.get_user_by_token_hash(session, hash_token(raw_token))


async def issue_personal_token(
    session: AsyncSession, user: User, label: str = "mcp-client"
) -> str:
    """Issue a new personal MCP bearer token for an authenticated user."""
    raw_token = generate_raw_token()
    await user_repo.create_api_token(
        session,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        label=label.strip() or "mcp-client",
    )
    await session.commit()
    return raw_token


async def update_user_profile(
    session: AsyncSession,
    user: User,
    *,
    name: str | None = None,
    address: str | None = None,
    city: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    default_budget_rupees: int | None = None,
) -> Profile:
    """Update profile fields for the authenticated user."""
    norm_city = normalize_city(city) if city is not None else None
    lat_lng = city_center(norm_city) if norm_city is not None else (None, None)
    norm_diet = _normalize_diet(diet) if diet is not None else None
    norm_allergens = _normalize_allergens(allergens) if allergens is not None else None
    budget_paise = (
        max(default_budget_rupees, 0) * 100 if default_budget_rupees is not None else None
    )

    updated = await user_repo.update_profile(
        session,
        user.profile,
        name=name.strip() if name is not None else None,
        address=address.strip() if address is not None else None,
        city=norm_city,
        lat=lat_lng[0],
        lng=lat_lng[1],
        diet=norm_diet,
        allergens=norm_allergens,
        default_budget_paise=budget_paise,
    )
    await session.commit()
    return updated
