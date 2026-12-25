from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.constraints import is_explicit_yes, merge_session_constraints
from app.db import get_db
from app.main import create_app
from app.models import Base, Dish, Restaurant


@pytest.fixture
async def usual_client() -> AsyncIterator[AsyncClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        session.add(
            Restaurant(
                id="R001",
                name="Spice Hub",
                city="Bengaluru",
                cuisine="South Indian",
                description="Fresh dosas",
                lat=12.96801,
                lng=77.5871,
                rating=4.6,
                open_hours="10:00-23:00",
                is_open=True,
                price_band=2,
            )
        )
        session.add_all(
            [
                Dish(
                    id="D0001",
                    restaurant_id="R001",
                    name="Masala Dosa",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=3,
                    allergens=[],
                    price_paise=25_000,
                    prep_minutes=12,
                    rating=4.6,
                ),
                Dish(
                    id="D0002",
                    restaurant_id="R001",
                    name="Peanut Idli",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=1,
                    allergens=["peanut"],
                    price_paise=12_000,
                    prep_minutes=10,
                    rating=4.2,
                ),
            ]
        )
        await session.commit()

    test_app = create_app()

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=test_app), base_url="http://test"
        ) as client:
            yield client
    finally:
        test_app.dependency_overrides.clear()
        await engine.dispose()


async def test_usual_orders_rechecked_against_updated_profile(
    usual_client: AsyncClient,
) -> None:
    tok = (
        await usual_client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        )
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Order both D0001 and D0002 while no peanut restriction is set
    await usual_client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
    )
    await usual_client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0002", "quantity": 2}
    )
    conf_id = (await usual_client.post("/api/orders/preview", headers=headers)).json()[
        "confirmation_id"
    ]
    await usual_client.post(
        "/api/orders", headers=headers, json={"confirmation_id": conf_id}
    )

    usual_before = (await usual_client.get("/api/orders/usual", headers=headers)).json()
    assert {u["dish_id"] for u in usual_before} == {"D0001", "D0002"}

    # User updates profile to block peanut -> D0002 must be filtered out of usuals
    await usual_client.put(
        "/api/profile", headers=headers, json={"allergens": ["peanut"]}
    )
    usual_after = (await usual_client.get("/api/orders/usual", headers=headers)).json()
    assert [u["dish_id"] for u in usual_after] == ["D0001"]


def test_hinglish_constraints_and_confirmations() -> None:
    merged = merge_session_constraints({}, "Bhai bina peanut ek spicy veg dosa under 300")
    assert "peanut" in merged["allergens"]
    assert merged["max_budget"] == 300
    assert is_explicit_yes("haan") is True
    assert is_explicit_yes("theek hai") is True
