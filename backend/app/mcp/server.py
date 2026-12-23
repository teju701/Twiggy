from typing import Any

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp

from app.mcp.auth import MCPBearerAuthMiddleware, get_mcp_user, mcp_db_session
from app.services import catalog_service, commerce_service
from app.services.catalog_service import CatalogNotFoundError
from app.services.commerce_service import CommerceError

mcp_server = MCPServer("Twiggy Genie")


def _err(
    code: str, message: str, suggestions: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "suggestions": suggestions or []}}


@mcp_server.tool()
async def search_restaurants(
    query: str | None = None,
    cuisine: str | None = None,
    veg: bool | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
) -> dict[str, Any]:
    """Search open restaurants in the user's city with policy, price (rupees), and ETA filters."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        hits = await catalog_service.search_restaurants(
            session,
            user,
            query=query,
            cuisine=cuisine,
            veg=veg,
            max_price=max_price,
            min_rating=min_rating,
            max_eta_min=max_eta_min,
        )
    return {"restaurants": [h.model_dump() for h in hits]}


@mcp_server.tool()
async def get_menu(restaurant_id: str) -> dict[str, Any]:
    """Fetch a restaurant's menu with every dish marked allowed or blocked with reasons."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            menu = await catalog_service.get_menu(session, user, restaurant_id)
        except CatalogNotFoundError as exc:
            return _err("RESTAURANT_NOT_FOUND", exc.message)
    return menu.model_dump()


@mcp_server.tool()
async def add_to_cart(dish_id: str, quantity: int = 1) -> dict[str, Any]:
    """Set absolute quantity for a dish in the cart (0 removes). Enforces diet & allergen rules."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            cart = await commerce_service.add_to_cart(
                session, user, dish_id=dish_id, quantity=quantity
            )
        except CommerceError as exc:
            return _err(exc.code, exc.message, exc.suggestions)
    return cart.model_dump()


@mcp_server.tool()
async def view_cart() -> dict[str, Any]:
    """View the current user's cart, total, ETA, and safety policy report."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            cart = await commerce_service.view_cart(session, user)
        except CommerceError as exc:
            return _err(exc.code, exc.message, exc.suggestions)
    return cart.model_dump()


@mcp_server.tool()
async def preview_order() -> dict[str, Any]:
    """Preview the cart and generate a single-use 5-minute confirmation_id for place_order."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            preview = await commerce_service.preview_order(session, user)
        except CommerceError as exc:
            return _err(exc.code, exc.message, exc.suggestions)
    return preview.model_dump()


@mcp_server.tool()
async def place_order(
    confirmation_id: str,
    acknowledge_high_value: bool = False,
) -> dict[str, Any]:
    """Place an order using a valid confirmation_id from preview_order."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            order = await commerce_service.place_order(
                session,
                user,
                confirmation_id=confirmation_id,
                acknowledge_high_value=acknowledge_high_value,
            )
        except CommerceError as exc:
            return _err(exc.code, exc.message, exc.suggestions)
    return order.model_dump()


@mcp_server.tool()
async def track_order(order_id: str) -> dict[str, Any]:
    """Track an order's live simulated status and timeline."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            order = await commerce_service.track_order(session, user, order_id)
        except CommerceError as exc:
            return _err(exc.code, exc.message, exc.suggestions)
    return order.model_dump()


@mcp_server.tool()
async def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancel an order if it has not yet reached PREPARING."""
    user = get_mcp_user()
    async with mcp_db_session() as session:
        try:
            order = await commerce_service.cancel_order(session, user, order_id)
        except CommerceError as exc:
            return _err(exc.code, exc.message, exc.suggestions)
    return order.model_dump()


def build_mcp_asgi_app() -> ASGIApp:
    """Build the Streamable HTTP MCP ASGI app wrapped with Bearer token auth."""
    starlette_app = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return MCPBearerAuthMiddleware(starlette_app)
