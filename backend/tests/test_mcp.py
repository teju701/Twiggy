import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import get_db
from app.main import create_app
from app.mcp.auth import set_mcp_db_override
from app.mcp.server import mcp_server
from app.models import Base, Dish, Restaurant
from app.models.commerce import Confirmation


@asynccontextmanager
async def _mcp_test_app() -> AsyncIterator[
    tuple[FastAPI, str, str, async_sessionmaker[AsyncSession]]
]:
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
                    name="Spicy Masala Dosa",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=4,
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
    set_mcp_db_override(_override_get_db)

    try:
        async with mcp_server.session_manager.run():
            async with AsyncClient(
                transport=ASGITransport(app=test_app), base_url="http://testserver"
            ) as client:
                tok1_res = await client.post(
                    "/api/eval/token",
                    json={
                        "diet": "veg",
                        "allergens": ["peanut"],
                        "city": "Bengaluru",
                        "budget": 5000,
                    },
                )
                tok2_res = await client.post(
                    "/api/eval/token",
                    json={
                        "diet": "veg",
                        "allergens": [],
                        "city": "Bengaluru",
                        "budget": 5000,
                    },
                )
                assert tok1_res.status_code == 201
                assert tok2_res.status_code == 201
                yield test_app, tok1_res.json()["token"], tok2_res.json()["token"], session_factory
    finally:
        set_mcp_db_override(None)
        test_app.dependency_overrides.clear()
        await engine.dispose()


def _parse_tool_json(result: Any) -> dict[str, Any]:
    text = result.content[0].text
    return json.loads(text)  # type: ignore[no-any-return]


@pytest.mark.asyncio
async def test_mcp_requires_bearer_token() -> None:
    async with _mcp_test_app() as (test_app, _, _, _):
        async with AsyncClient(
            transport=ASGITransport(app=test_app), base_url="http://testserver"
        ) as client:
            for path in ("/mcp", "/mcp/"):
                no_auth = await client.post(
                    path, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}
                )
                assert no_auth.status_code == 401

                bad_auth = await client.post(
                    path,
                    headers={"Authorization": "Bearer twg_invalid"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                )
                assert bad_auth.status_code == 401


@pytest.mark.asyncio
async def test_mcp_tools_discovery_and_end_to_end_order() -> None:
    async with _mcp_test_app() as (test_app, token, _, _):
        http_client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=test_app),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {token}"},
        )
        async with http_client:
            # Test /mcp without trailing slash (no 307 redirect)
            async with streamable_http_client(
                "http://testserver/mcp", http_client=http_client
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()

                    tools_res = await session.list_tools()
                    names = {t.name for t in tools_res.tools}
                    assert names == {
                        "search_restaurants",
                        "get_menu",
                        "add_to_cart",
                        "view_cart",
                        "preview_order",
                        "place_order",
                        "track_order",
                        "cancel_order",
                    }

                    search = _parse_tool_json(
                        await session.call_tool("search_restaurants", {"query": "Dosa"})
                    )
                    assert len(search["restaurants"]) == 1
                    assert search["restaurants"][0]["id"] == "R001"

                    menu = _parse_tool_json(
                        await session.call_tool("get_menu", {"restaurant_id": "R001"})
                    )
                    dishes = {d["id"]: d for d in menu["dishes"]}
                    assert dishes["D0001"]["allowed"] is True
                    assert dishes["D0002"]["allowed"] is False

                    # Peanut dish blocked over MCP with suggestion
                    blocked = _parse_tool_json(
                        await session.call_tool(
                            "add_to_cart", {"dish_id": "D0002", "quantity": 1}
                        )
                    )
                    assert blocked["error"]["code"] == "ALLERGEN_MATCH"
                    assert blocked["error"]["suggestions"][0]["id"] == "D0001"

                    # Add safe dish -> preview -> place -> track -> cancel
                    cart = _parse_tool_json(
                        await session.call_tool(
                            "add_to_cart", {"dish_id": "D0001", "quantity": 1}
                        )
                    )
                    assert cart["total"] == 250

                    viewed = _parse_tool_json(await session.call_tool("view_cart", {}))
                    assert viewed["policy_report"]["allowed"] is True

                    preview = _parse_tool_json(await session.call_tool("preview_order", {}))
                    conf_id = preview["confirmation_id"]

                    order = _parse_tool_json(
                        await session.call_tool("place_order", {"confirmation_id": conf_id})
                    )
                    assert order["status"] == "PLACED"

                    tracked = _parse_tool_json(
                        await session.call_tool("track_order", {"order_id": order["id"]})
                    )
                    assert tracked["id"] == order["id"]

                    cancelled = _parse_tool_json(
                        await session.call_tool("cancel_order", {"order_id": order["id"]})
                    )
                    assert cancelled["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_mcp_confirmation_security_failures() -> None:
    async with _mcp_test_app() as (test_app, tok1, tok2, session_factory):
        client1 = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=test_app),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {tok1}"},
        )
        client2 = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=test_app),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {tok2}"},
        )
        async with client1, client2:
            async with (
                streamable_http_client("http://testserver/mcp", http_client=client1) as (
                    r1,
                    w1,
                ),
                streamable_http_client("http://testserver/mcp", http_client=client2) as (
                    r2,
                    w2,
                ),
            ):
                async with ClientSession(r1, w1) as s1, ClientSession(r2, w2) as s2:
                    await s1.initialize()
                    await s2.initialize()

                    # User 1 adds 9x Rs 250 = Rs 2,250 (> Rs 2,000)
                    await s1.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 9})
                    prev1 = _parse_tool_json(await s1.call_tool("preview_order", {}))
                    conf1 = prev1["confirmation_id"]
                    assert prev1["high_value"] is True

                    # 1. Fake confirmation id fails
                    fake = _parse_tool_json(
                        await s1.call_tool(
                            "place_order",
                            {"confirmation_id": "fake-id", "acknowledge_high_value": True},
                        )
                    )
                    assert fake["error"]["code"] == "CONFIRMATION_NOT_FOUND"

                    # 2. Other user's confirmation id fails
                    await s2.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 9})
                    other_user = _parse_tool_json(
                        await s2.call_tool(
                            "place_order",
                            {"confirmation_id": conf1, "acknowledge_high_value": True},
                        )
                    )
                    assert other_user["error"]["code"] == "CONFIRMATION_NOT_FOUND"

                    # 3. Over Rs 2,000 without acknowledge_high_value fails
                    no_ack = _parse_tool_json(
                        await s1.call_tool("place_order", {"confirmation_id": conf1})
                    )
                    assert no_ack["error"]["code"] == "HIGH_VALUE_ACK_REQUIRED"

                    # 4. Stale cart invalidates confirmation
                    await s1.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                    stale = _parse_tool_json(
                        await s1.call_tool("place_order", {"confirmation_id": conf1})
                    )
                    assert stale["error"]["code"] == "STALE_CART"

                    # 5. Fresh preview -> place -> reuse fails
                    prev2 = _parse_tool_json(await s1.call_tool("preview_order", {}))
                    conf2 = prev2["confirmation_id"]
                    ok = _parse_tool_json(
                        await s1.call_tool("place_order", {"confirmation_id": conf2})
                    )
                    assert ok["status"] == "PLACED"

                    await s1.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                    reused = _parse_tool_json(
                        await s1.call_tool("place_order", {"confirmation_id": conf2})
                    )
                    assert reused["error"]["code"] == "CONFIRMATION_ALREADY_USED"

                    # 6. Expired confirmation fails
                    prev3 = _parse_tool_json(await s1.call_tool("preview_order", {}))
                    conf3 = prev3["confirmation_id"]
                    async with session_factory() as db_sess:
                        await db_sess.execute(
                            update(Confirmation)
                            .where(Confirmation.id == conf3)
                            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
                        )
                        await db_sess.commit()
                    expired = _parse_tool_json(
                        await s1.call_tool("place_order", {"confirmation_id": conf3})
                    )
                    assert expired["error"]["code"] == "CONFIRMATION_EXPIRED"
