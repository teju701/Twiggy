from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import get_db
from app.main import app
from app.models import Base


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as async_client:
            yield async_client
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_signup_login_and_profile_update(client: AsyncClient) -> None:
    signup_res = await client.post(
        "/api/auth/signup",
        json={
            "email": "student@example.com",
            "password": "strong-password-123",
            "name": "Tejas",
            "address": "Indiranagar",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["Peanut", "dairy"],
            "default_budget": 450,
        },
    )
    assert signup_res.status_code == 201
    data = signup_res.json()
    assert data["token"].startswith("twg_")
    assert data["profile"]["diet"] == "veg"
    assert data["profile"]["allergens"] == ["dairy", "peanut"]
    assert data["profile"]["default_budget_paise"] == 45000

    # Duplicate email must fail with 409
    dup_res = await client.post(
        "/api/auth/signup",
        json={"email": "student@example.com", "password": "strong-password-123"},
    )
    assert dup_res.status_code == 409

    # Wrong password rejected
    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "student@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    # Valid login returns working token
    login_res = await client.post(
        "/api/auth/login",
        json={"email": "student@example.com", "password": "strong-password-123"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["token"]

    # Update profile
    put_res = await client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"diet": "jain", "city": "Mumbai", "default_budget": 600},
    )
    assert put_res.status_code == 200
    updated = put_res.json()
    assert updated["diet"] == "jain"
    assert updated["city"] == "Mumbai"
    assert updated["default_budget_paise"] == 60000


async def test_eval_token_creates_fresh_isolated_users_for_all_diets(
    client: AsyncClient,
) -> None:
    tokens: list[str] = []
    for diet in ("veg", "jain", "eggetarian", "nonveg"):
        res = await client.post(
            "/api/eval/token",
            json={
                "diet": diet,
                "allergens": ["peanut"],
                "city": "Chennai",
                "budget": 500,
            },
        )
        assert res.status_code == 201
        token = res.json()["token"]
        assert token.startswith("twg_")
        tokens.append(token)

        prof_res = await client.get(
            "/api/profile", headers={"Authorization": f"Bearer {token}"}
        )
        assert prof_res.status_code == 200
        prof = prof_res.json()
        assert prof["diet"] == diet
        assert prof["allergens"] == ["peanut"]
        assert prof["city"] == "Chennai"
        assert prof["default_budget"] == 500

    # All 4 tokens belong to distinct users
    user_ids = []
    for tok in tokens:
        r = await client.get("/api/profile", headers={"Authorization": f"Bearer {tok}"})
        user_ids.append(r.json()["user_id"])
    assert len(set(user_ids)) == 4


async def test_unauthenticated_profile_rejected(client: AsyncClient) -> None:
    res = await client.get("/api/profile")
    assert res.status_code == 401
