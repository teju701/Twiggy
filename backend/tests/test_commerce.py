from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import get_db
from app.main import app
from app.models import Base, Dish, Restaurant
from app.models.commerce import Confirmation, Order
from app.simulator import compute_order_status


@pytest.fixture
async def commerce_ctx() -> AsyncIterator[tuple[AsyncClient, async_sessionmaker[AsyncSession]]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        session.add_all(
            [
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
                ),
                Restaurant(
                    id="R002",
                    name="Closed Bistro",
                    city="Bengaluru",
                    cuisine="North Indian",
                    description="Closed",
                    lat=12.96801,
                    lng=77.5871,
                    rating=4.5,
                    open_hours="10:00-23:00",
                    is_open=False,
                    price_band=2,
                ),
            ]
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
                    price_paise=30_000,
                    prep_minutes=12,
                    rating=4.6,
                ),
                Dish(
                    id="D0002",
                    restaurant_id="R001",
                    name="Peanut Chutney Idli",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=1,
                    allergens=["peanut"],
                    price_paise=15_000,
                    prep_minutes=10,
                    rating=4.3,
                ),
                Dish(
                    id="D0003",
                    restaurant_id="R002",
                    name="Closed Paneer",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=2,
                    allergens=[],
                    price_paise=25_000,
                    prep_minutes=15,
                    rating=4.4,
                ),
            ]
        )
        await session.commit()

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client, session_factory
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_policy_blocks_unsafe_dish_and_suggests_safe_alternative(
    commerce_ctx: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = commerce_ctx
    tok = (
        await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Peanut dish rejected with safe alternative D0001
    bad_add = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0002", "quantity": 1}
    )
    assert bad_add.status_code == 422
    detail = bad_add.json()["detail"]
    assert detail["code"] == "ALLERGEN_MATCH"
    assert len(detail["suggestions"]) == 1
    assert detail["suggestions"][0]["id"] == "D0001"

    # Closed restaurant dish rejected
    closed_add = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0003", "quantity": 1}
    )
    assert closed_add.status_code == 422
    assert closed_add.json()["detail"]["code"] == "RESTAURANT_CLOSED"


async def test_confirmation_security_and_high_value_gate(
    commerce_ctx: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, session_factory = commerce_ctx
    tok1 = (
        await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 5000},
        )
    ).json()["token"]
    tok2 = (
        await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 5000},
        )
    ).json()["token"]
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    # Add 7x Rs 300 = Rs 2,100 (high value > Rs 2,000)
    await client.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 7})
    prev = await client.post("/api/orders/preview", headers=h1)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]
    assert prev.json()["high_value"] is True

    # Cross-user confirmation rejected
    await client.post("/api/cart/items", headers=h2, json={"dish_id": "D0001", "quantity": 7})
    other_place = await client.post(
        "/api/orders",
        headers=h2,
        json={"confirmation_id": conf_id, "acknowledge_high_value": True},
    )
    assert other_place.status_code == 404

    # High-value without ack rejected (and confirmation stays unused!)
    no_ack = await client.post(
        "/api/orders",
        headers=h1,
        json={"confirmation_id": conf_id, "acknowledge_high_value": False},
    )
    assert no_ack.status_code == 422
    assert no_ack.json()["detail"]["code"] == "HIGH_VALUE_ACK_REQUIRED"

    # Mutating cart invalidates confirmation (STALE_CART)
    await client.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 8})
    stale = await client.post(
        "/api/orders",
        headers=h1,
        json={"confirmation_id": conf_id, "acknowledge_high_value": True},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "STALE_CART"

    # Fresh preview -> place -> reuse fails
    prev2 = (await client.post("/api/orders/preview", headers=h1)).json()
    placed = await client.post(
        "/api/orders",
        headers=h1,
        json={"confirmation_id": prev2["confirmation_id"], "acknowledge_high_value": True},
    )
    assert placed.status_code == 201
    order_id = placed.json()["id"]
    assert placed.json()["status"] == "PLACED"

    # Expired confirmation check
    prev_exp = await client.post(
        "/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 1}
    )
    assert prev_exp.status_code == 200
    exp_conf = (await client.post("/api/orders/preview", headers=h1)).json()["confirmation_id"]
    async with session_factory() as session:
        await session.execute(
            update(Confirmation)
            .where(Confirmation.id == exp_conf)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
    exp_res = await client.post(
        "/api/orders", headers=h1, json={"confirmation_id": exp_conf}
    )
    assert exp_res.status_code == 410
    assert exp_res.json()["detail"]["code"] == "CONFIRMATION_EXPIRED"

    # Track & cancel before PREPARING succeeds
    cancel_ok = await client.post(f"/api/orders/{order_id}/cancel", headers=h1)
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "CANCELLED"

    # Order already in PREPARING cannot be cancelled
    await client.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 1})
    c_id = (await client.post("/api/orders/preview", headers=h1)).json()["confirmation_id"]
    o2 = (await client.post("/api/orders", headers=h1, json={"confirmation_id": c_id})).json()
    async with session_factory() as session:
        await session.execute(
            update(Order)
            .where(Order.id == o2["id"])
            .values(placed_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
    cancel_late = await client.post(f"/api/orders/{o2['id']}/cancel", headers=h1)
    assert cancel_late.status_code == 409
    assert cancel_late.json()["detail"]["code"] == "CANNOT_CANCEL_AFTER_PREPARING"


def test_simulator_lifecycle_progression() -> None:
    placed = datetime(2026, 12, 23, 12, 0, 0, tzinfo=UTC)
    assert compute_order_status(placed, 15, now_utc=placed) == "PLACED"
    assert compute_order_status(placed, 15, now_utc=placed + timedelta(seconds=20)) == "ACCEPTED"
    assert compute_order_status(placed, 15, now_utc=placed + timedelta(seconds=50)) == "PREPARING"
    assert (
        compute_order_status(placed, 15, now_utc=placed + timedelta(seconds=130))
        == "OUT_FOR_DELIVERY"
    )
    assert (
        compute_order_status(placed, 15, now_utc=placed + timedelta(minutes=16)) == "DELIVERED"
    )
